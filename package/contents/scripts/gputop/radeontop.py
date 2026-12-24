# SPDX-License-Identifier: MIT
"""Stream per-block GPU usage from one long-lived ``radeontop`` child process.

``radeontop -d -`` prints one line per interval. A daemon thread reads them and
keeps the latest sample; starting and restarting the child happens in poll(),
which must be called from the daemon's main thread (see _child_setup).
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from typing import Optional, Tuple

BLOCK_KEYS = ("gpu", "ee", "vgt", "ta", "sx", "sh", "spi", "sc", "pa", "db", "cb")
_MEMORY_FIELDS = ("vram", "gtt")
_CLOCK_FIELDS = ("mclk", "sclk")
METRIC_KEYS = (
    "vram_pct", "vram_mib", "gtt_pct", "gtt_mib",
    "mclk_pct", "mclk_mhz", "sclk_pct", "sclk_mhz",
)

TICKS_PER_SECOND = 60     # radeontop defaults to 120; 60 halves its CPU cost
MIN_BACKOFF = 2.0
MAX_BACKOFF = 60.0
STABLE_AFTER = 30.0       # a child that lived this long resets the backoff
MISSING_RECHECK = 30.0    # how often to look for radeontop on PATH again

_LINE_RE = re.compile(r"^\s*\d+(?:\.\d+)?:\s*bus\s+[0-9a-fA-F]+\s*,(.*)$")
_PERCENT_RE = re.compile(r"^(\d+(?:\.\d+)?)%$")
_VALUE_RE = re.compile(r"^(\d+(?:\.\d+)?)([a-zA-Z]+)$")
_MIB_PER_UNIT = {"kb": 1.0 / 1024.0, "mb": 1.0, "gb": 1024.0}  # radeontop's "mb" is MiB
_MHZ_PER_UNIT = {"mhz": 1.0, "ghz": 1000.0}

_PR_SET_PDEATHSIG = 1
try:
    # Resolved in the parent so that the forked child only has to make the call
    _prctl = ctypes.CDLL(None, use_errno=True).prctl
except (OSError, AttributeError):
    _prctl = None


def parse_line(text: str) -> Optional[dict]:
    """Parse one radeontop dump line.

    Returns {"blocks": {...}, "vram_pct": ..., ...} with every key present and
    None for fields the GPU does not report, or None if this is not a data line.
    """
    match = _LINE_RE.match(text or "")
    if not match:
        return None

    blocks = {key: None for key in BLOCK_KEYS}
    sample = {key: None for key in METRIC_KEYS}
    found = False

    for field in match.group(1).split(","):
        parts = field.split()
        if len(parts) < 2:
            continue
        name = parts[0]
        percent_match = _PERCENT_RE.match(parts[1])
        percent = min(100.0, float(percent_match.group(1))) if percent_match else None

        if name in blocks:
            blocks[name] = percent
            found = found or percent is not None
            continue

        if name in _MEMORY_FIELDS:
            suffix, units = "mib", _MIB_PER_UNIT
        elif name in _CLOCK_FIELDS:
            suffix, units = "mhz", _MHZ_PER_UNIT
        else:
            continue
        sample[f"{name}_pct"] = percent
        value_match = _VALUE_RE.match(parts[2]) if len(parts) > 2 else None
        if value_match:
            factor = units.get(value_match.group(2).lower())
            if factor is not None:
                sample[f"{name}_{suffix}"] = round(float(value_match.group(1)) * factor, 2)
        found = found or percent is not None or sample[f"{name}_{suffix}"] is not None

    if not found:
        return None
    sample["blocks"] = blocks
    return sample


def status_block(sample: Optional[dict], error: Optional[str]) -> dict:
    """Build the "radeontop" object of a GPU snapshot (the contract the widget reads)."""
    blocks = sample["blocks"] if sample else {}
    status = {
        "available": sample is not None,
        "error": None if sample else error,
        "blocks": {key: blocks.get(key) for key in BLOCK_KEYS},
    }
    for key in METRIC_KEYS:
        status[key] = sample[key] if sample else None
    return status


def pci_bus(pci: str) -> str:
    """'0000:74:00.0' -> '74' (radeontop -b takes the bus number in hex)."""
    parts = pci.split(":")
    return parts[-2] if len(parts) >= 2 else ""


def _child_setup(parent_pid: int):
    """Make the kernel kill the child when the daemon dies, even by SIGKILL.

    PR_SET_PDEATHSIG fires when the spawning *thread* exits, so the child has to
    be spawned from a thread that lives as long as the daemon.
    """

    def setup() -> None:
        if _prctl is not None:
            _prctl(_PR_SET_PDEATHSIG, int(signal.SIGKILL), 0, 0, 0)
            if os.getppid() != parent_pid:  # the parent died before prctl took effect
                os._exit(1)

    return setup


class RadeontopReader:
    """Owns the radeontop child of one PCI bus and exposes its latest sample."""

    def __init__(
        self,
        bus: str,
        interval: float = 1.0,
        binary: str = "radeontop",
        ticks: int = TICKS_PER_SECOND,
        min_backoff: float = MIN_BACKOFF,
        max_backoff: float = MAX_BACKOFF,
        stable_after: float = STABLE_AFTER,
        missing_recheck: float = MISSING_RECHECK,
        stale_after: Optional[float] = None,
    ):
        self.bus = bus
        self.binary = binary
        self.ticks = int(ticks)
        self.period = max(1, int(interval))  # radeontop -i takes whole seconds
        self.stale_after = stale_after if stale_after is not None else max(3.0, 3.0 * interval)
        self.min_backoff = min_backoff
        self.max_backoff = max_backoff
        self.stable_after = stable_after
        self.missing_recheck = missing_recheck

        self._lock = threading.Lock()
        self._settled = threading.Event()  # a sample arrived or the child's output ended
        self._process: Optional[subprocess.Popen] = None
        self._thread: Optional[threading.Thread] = None
        self._closed = False
        self._reset_state()

    def _reset_state(self) -> None:
        self._sample: Optional[dict] = None
        self._sample_time = 0.0
        self._output = ""           # last non-data line printed by the child
        self._failure = ""          # why the previous child is gone
        self._backoff = self.min_backoff
        self._next_spawn = 0.0
        self._spawned_at = 0.0

    @property
    def pid(self) -> Optional[int]:
        return self._process.pid if self._process is not None else None

    def command(self, binary: str) -> list:
        return [
            binary, "-d", "-", "-i", str(self.period),
            "-t", str(self.ticks), "-b", self.bus,
        ]

    def poll(self) -> None:
        """Start the child, or notice its death and restart it after a backoff.

        Never blocks for long. Call it from the daemon's main thread only.
        """
        if self._closed:
            return
        now = time.monotonic()
        if self._process is not None:
            code = self._process.poll()
            if code is None:
                return
            self._reap(code, now)
        if now >= self._next_spawn:
            self._spawn(now)

    def _spawn(self, now: float) -> None:
        path = shutil.which(self.binary)
        if not path:
            self._failure = "radeontop is not installed"
            self._next_spawn = now + self.missing_recheck
            self._settled.set()
            return

        env = dict(os.environ, LC_ALL="C")
        try:
            process = subprocess.Popen(
                self.command(path),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                env=env,
                close_fds=True,
                preexec_fn=_child_setup(os.getpid()),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            self._failure = f"radeontop could not be started: {exc}"
            self._delay_restart(now)
            self._settled.set()
            return

        if self._failure == "radeontop is not installed":
            self._failure = ""
        with self._lock:
            self._process = process
            self._output = ""
            self._spawned_at = now
        self._settled.clear()
        self._thread = threading.Thread(
            target=self._read, args=(process,), name=f"radeontop-{self.bus}", daemon=True
        )
        self._thread.start()

    def _read(self, process: subprocess.Popen) -> None:
        try:
            for raw in iter(process.stdout.readline, b""):
                line = raw.decode("utf-8", "replace").strip()
                sample = parse_line(line)
                with self._lock:
                    if process is not self._process:
                        return
                    if sample is not None:
                        self._sample = sample
                        self._sample_time = time.monotonic()
                        self._failure = ""
                        self._settled.set()
                    elif line and not line.startswith("Dumping to"):
                        self._output = line[:200]
        except (OSError, ValueError):
            pass  # the pipe was closed under us
        finally:
            if process is self._process:
                self._settled.set()

    def _delay_restart(self, now: float) -> None:
        self._next_spawn = now + self._backoff
        self._backoff = min(self.max_backoff, self._backoff * 2.0)

    def _reap(self, code: int, now: float) -> None:
        process = self._process
        if self._thread is not None:
            self._thread.join(timeout=0.5)  # collect the last words of the child
        with self._lock:
            self._process = None
            reason = self._output or (
                f"killed by signal {-code}" if code < 0 else f"exit code {code}"
            )
            self._failure = f"radeontop exited: {reason}"
        self._release(process)
        if now - self._spawned_at >= self.stable_after:
            self._backoff = self.min_backoff
        self._delay_restart(now)

    def _release(self, process: subprocess.Popen) -> None:
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=1.0)
        # Closing a pipe another thread is still blocked on would block us too
        if process.stdout is not None and (thread is None or not thread.is_alive()):
            process.stdout.close()

    def sample(self) -> Tuple[Optional[dict], Optional[float]]:
        """Return (latest sample, its age in seconds), or (None, None)."""
        with self._lock:
            if self._sample is None:
                return None, None
            return self._sample, time.monotonic() - self._sample_time

    def fresh_sample(self) -> Optional[dict]:
        """Return the latest sample only if it is recent enough to be shown."""
        sample, age = self.sample()
        if sample is None or age > self.stale_after:
            return None
        return sample

    def error(self) -> Optional[str]:
        """Explain why there is no fresh sample; None when there is one."""
        if self.fresh_sample() is not None:
            return None
        with self._lock:
            if self._failure:
                return self._failure
            running_for = time.monotonic() - self._spawned_at
            starting = self._process is None or running_for <= self.stale_after + self.period
            if self._sample is None and starting:
                return "radeontop is starting"
            detail = f": {self._output}" if self._output else ""
            return f"radeontop is not producing data{detail}"

    def wait_for_sample(self, timeout: float) -> bool:
        """Block until a sample arrives, the child gives up or the timeout expires."""
        if self._process is None:
            return self._sample is not None
        if self._settled.wait(timeout) and self._sample is None:
            try:
                self._process.wait(timeout=0.5)  # output ended: let poll() see the exit
            except subprocess.TimeoutExpired:
                pass
        return self._sample is not None

    def stop(self) -> None:
        """Terminate and reap the child. A later poll() starts a new one."""
        with self._lock:
            process, self._process = self._process, None
        if process is not None:
            try:
                process.terminate()
                try:
                    process.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=1.0)
            except (OSError, subprocess.TimeoutExpired):
                pass
            self._release(process)
        with self._lock:
            self._reset_state()

    def close(self) -> None:
        """Stop the child for good."""
        self._closed = True
        self.stop()
