#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
"""gpu-topd: the data daemon of the Radeontop GPU Monitor Plasma widget (org.hao.gputop.radeontop).

- AMD and Intel GPUs are read from kernel sysfs / hwmon / RAPL / DRM fdinfo.
- AMD GPUs additionally get per-block usage from one long-lived radeontop child each.
- No D3 wake-ups: power/runtime_status is checked before any hardware sensor is read.
- One process collects every GPU, each with its own 60-frame history.
- Atomic writes: a temporary file is os.replace()d, so the widget's `cat` always gets full JSON.

Modes:
    --ensure      Start if needed. Unchanged arguments only print the snapshot path;
                  changed arguments restart the running instance.
    --foreground  Run the collection loop (normally started by --ensure).
    --stop        Stop the running instance.
    --status      Print the instance state, for troubleshooting.
    --once        Collect one frame to stdout without writing files.
"""

from __future__ import annotations

import argparse
import errno
import fcntl
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from typing import Dict, List, Optional

# Import the sibling gputop package no matter which directory the script is run from
SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from gputop.discovery import GpuDevice, discover_gpus
from gputop.fdinfo import FdinfoTracker
from gputop.providers import AmdProvider, GpuProvider, IntelProvider, NvidiaProvider
from gputop.radeontop import RadeontopReader, pci_bus

APP_NAME = "kde-radeontop"
SCHEMA_VERSION = 2
HISTORY_LEN = 60          # frames kept per GPU for the popup sparklines
MAX_PROCESSES = 64        # processes kept per GPU in a snapshot
GUARD_INTERVAL = 5.0      # how often plasmashell and the heartbeat are checked
HEARTBEAT_TIMEOUT = 90.0  # no --ensure for this long means the widget was removed
REDISCOVER_INTERVAL = 30.0  # rescan DRM devices (eGPU hotplug)


# --------------------------------------------------------------------------- #
# Paths and file helpers
# --------------------------------------------------------------------------- #
def base_dir() -> str:
    runtime = os.environ.get("XDG_RUNTIME_DIR", "")
    if runtime and os.path.isdir(runtime) and os.access(runtime, os.W_OK):
        return os.path.join(runtime, APP_NAME)
    return os.path.join("/tmp", f"{APP_NAME}-{os.getuid()}")


def cache_dir() -> str:
    cache = os.environ.get("XDG_CACHE_HOME", "") or os.path.join(
        os.path.expanduser("~"), ".cache"
    )
    return os.path.join(cache, APP_NAME)


def snapshot_path() -> str:
    return os.path.join(base_dir(), "snapshot.json")


def pid_path() -> str:
    return os.path.join(base_dir(), "daemon.pid")


def lock_path() -> str:
    return os.path.join(base_dir(), "daemon.lock")


def args_path() -> str:
    return os.path.join(base_dir(), "daemon.args")


def heartbeat_path() -> str:
    return os.path.join(base_dir(), "daemon.hb")


def log_path() -> str:
    return os.path.join(cache_dir(), "daemon.log")


def ensure_dir(path: str) -> None:
    if path:
        os.makedirs(path, exist_ok=True)


def touch_heartbeat() -> None:
    try:
        path = heartbeat_path()
        ensure_dir(os.path.dirname(path))
        with open(path, "a", encoding="utf-8"):
            pass
        os.utime(path, None)
    except OSError:
        pass


def heartbeat_age() -> float:
    try:
        return time.time() - os.path.getmtime(heartbeat_path())
    except OSError:
        return float("inf")


def write_json_atomic(path: str, payload: dict) -> None:
    directory = os.path.dirname(path)
    ensure_dir(directory)
    tmp = os.path.join(directory, f".{os.path.basename(path)}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def read_json(path: str, default=None):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError as exc:
        return exc.errno == errno.EPERM
    return True


def read_argv(pid: int) -> List[str]:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as handle:
            raw = handle.read(4096)
    except OSError:
        return []
    return [part.decode("utf-8", "surrogateescape") for part in raw.split(b"\0") if part]


def plasmashell_running() -> bool:
    try:
        entries = os.listdir("/proc")
    except OSError:
        return True
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/comm", "rb") as handle:
                if handle.read(32).strip() == b"plasmashell":
                    return True
        except OSError:
            continue
    return False


def error_snapshot(message: str, hint: str = "") -> dict:
    return {
        "schema": SCHEMA_VERSION,
        "ok": False,
        "ts": time.time(),
        "interval": 1.0,
        "gpus": [],
        "error": message,
        "hint": hint,
    }


# --------------------------------------------------------------------------- #
# Multi-GPU collector
# --------------------------------------------------------------------------- #
def percent(used: float, total: float) -> float:
    return round(used / total * 100.0, 1) if total > 0 else 0.0


def create_provider(
    device: GpuDevice,
    interval: float = 1.0,
    radeontop_binary: Optional[str] = "radeontop",
) -> Optional[GpuProvider]:
    if device.vendor == "amd":
        reader = None
        if radeontop_binary:  # the child is only started by the first collect()
            reader = RadeontopReader(pci_bus(device.pci), interval=interval, binary=radeontop_binary)
        return AmdProvider(device, radeontop=reader)
    if device.vendor == "intel":
        return IntelProvider(device)
    if device.vendor == "nvidia" and NvidiaProvider.SUPPORTED:
        return NvidiaProvider(device)
    return None


class MultiGpuCollector:
    """Discovers all GPUs, samples them and keeps a history per GPU."""

    def __init__(
        self,
        interval: float = 1.0,
        max_processes: int = MAX_PROCESSES,
        drm_root: str = "/sys/class/drm",
        proc_root: str = "/proc",
        radeontop_binary: Optional[str] = "radeontop",
    ):
        self.interval = max(0.5, float(interval))
        self.max_processes = max(1, int(max_processes))
        self.drm_root = drm_root
        self.radeontop_binary = radeontop_binary
        self.fdinfo = FdinfoTracker(proc_root=proc_root)
        self.providers: Dict[str, GpuProvider] = {}
        self.ordered_ids: List[str] = []
        self.gfx_history: Dict[str, deque] = {}
        self.vram_history: Dict[str, deque] = {}
        self.gtt_history: Dict[str, deque] = {}
        self._last_discover: float = 0.0

    def refresh_devices(self, now: Optional[float] = None) -> None:
        ts = time.monotonic() if now is None else now
        devices = discover_gpus(drm_root=self.drm_root)
        new_ids: List[str] = []
        active_set = set()

        for dev in devices:
            if dev.id not in self.providers:
                provider = create_provider(dev, self.interval, self.radeontop_binary)
                if provider is None:
                    continue
                self.providers[dev.id] = provider
                self.gfx_history.setdefault(dev.id, deque(maxlen=HISTORY_LEN))
                self.vram_history.setdefault(dev.id, deque(maxlen=HISTORY_LEN))
                self.gtt_history.setdefault(dev.id, deque(maxlen=HISTORY_LEN))
            else:
                self.providers[dev.id].device = dev
            new_ids.append(dev.id)
            active_set.add(dev.id)

        # Forget unplugged devices
        for stale_id in list(self.providers.keys()):
            if stale_id not in active_set:
                self.providers.pop(stale_id).close()
                self.gfx_history.pop(stale_id, None)
                self.vram_history.pop(stale_id, None)
                self.gtt_history.pop(stale_id, None)

        self.ordered_ids = new_ids
        self._last_discover = ts

    def sample_once(self, now: Optional[float] = None, force_rescan: bool = False) -> dict:
        mono = time.monotonic() if now is None else now
        if not self.ordered_ids or (mono - self._last_discover) >= REDISCOVER_INTERVAL:
            self.refresh_devices(mono)

        if not self.ordered_ids:
            return error_snapshot(
                "No supported GPU detected",
                "Check that the amdgpu / i915 / xe kernel driver is loaded: ls /sys/class/drm",
            )

        target_pdevs = set(self.ordered_ids)
        fdinfo_map = self.fdinfo.sample(
            now=mono,
            force_rescan=force_rescan,
            target_pdevs=target_pdevs,
        )

        gpu_snapshots: List[dict] = []
        for gpu_id in self.ordered_ids:
            provider = self.providers[gpu_id]
            snap = provider.collect(fdinfo_map.get(gpu_id), mono, self.max_processes)

            gfx_hist = self.gfx_history[gpu_id]
            vram_hist = self.vram_history[gpu_id]
            gfx_hist.append(snap["load"]["gfx"])
            gtt_hist = self.gtt_history[gpu_id]
            vram_hist.append(percent(snap["vram"]["used"], snap["vram"]["total"]))
            gtt_hist.append(percent(snap["vram"]["gtt_used"], snap["vram"]["gtt_total"]))
            snap["hist"] = {
                "gfx": list(gfx_hist),
                "vram": list(vram_hist),
                "gtt": list(gtt_hist),
            }
            gpu_snapshots.append(snap)

        return {
            "schema": SCHEMA_VERSION,
            "ok": True,
            "ts": time.time(),
            "interval": self.interval,
            "gpus": gpu_snapshots,
        }

    def wait_for_radeontop(self, timeout: float) -> None:
        """Give the radeontop children started by sample_once() time for a first sample."""
        deadline = time.monotonic() + timeout
        for provider in self.providers.values():
            reader = getattr(provider, "radeontop", None)
            if reader is not None:
                reader.wait_for_sample(max(0.0, deadline - time.monotonic()))

    def close(self) -> None:
        for provider in self.providers.values():
            provider.close()
        self.providers.clear()


# --------------------------------------------------------------------------- #
# Daemon main loop
# --------------------------------------------------------------------------- #
class DaemonRunner:
    def __init__(self, options):
        self.options = options
        self.stop = threading.Event()
        self.collector = MultiGpuCollector(
            interval=options.interval,
            max_processes=options.max_processes,
        )
        self.frames = 0
        self.next_guard = time.monotonic() + GUARD_INTERVAL

    def log(self, message: str) -> None:
        if self.options.verbose:
            sys.stderr.write(f"[{time.strftime('%H:%M:%S')}] {message}\n")
            sys.stderr.flush()

    def _on_signal(self, signum, _frame) -> None:
        self.log(f"received signal {signum}, exiting")
        self.stop.set()

    def run(self) -> int:
        ensure_dir(os.path.dirname(self.options.out))
        ensure_dir(base_dir())
        ensure_dir(cache_dir())

        lock_handle = open(lock_path(), "a+")
        try:
            fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.log("another instance holds the lock, exiting")
            return 1
        self.lock_handle = lock_handle

        with open(pid_path(), "w", encoding="utf-8") as handle:
            handle.write(str(os.getpid()))

        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            try:
                signal.signal(sig, self._on_signal)
            except (ValueError, OSError):
                pass

        try:
            while not self.stop.is_set():
                t0 = time.monotonic()
                if self.options.guard and t0 >= self.next_guard:
                    self.next_guard = t0 + GUARD_INTERVAL
                    if not plasmashell_running():
                        self.log("plasmashell is gone, exiting")
                        break
                    if heartbeat_age() > HEARTBEAT_TIMEOUT:
                        self.log(f"no heartbeat for {HEARTBEAT_TIMEOUT:.0f} s, the widget was probably removed, exiting")
                        break

                snapshot = self.collector.sample_once(now=t0)
                write_json_atomic(self.options.out, snapshot)
                self.frames += 1

                if self.options.frames and self.frames >= self.options.frames:
                    break

                elapsed = time.monotonic() - t0
                sleep_time = max(0.05, self.options.interval - elapsed)
                self.stop.wait(sleep_time)
        finally:
            self.collector.close()
            try:
                os.unlink(pid_path())
            except OSError:
                pass
        return 0


# --------------------------------------------------------------------------- #
# Instance management
# --------------------------------------------------------------------------- #
def child_arguments(options) -> list:
    argv = [
        "--foreground",
        "--out", options.out,
        "--interval", str(options.interval),
        "--max-processes", str(options.max_processes),
    ]
    if options.guard:
        argv.append("--guard")
    if options.verbose:
        argv.append("--verbose")
    return argv


def daemon_signature(script: str, argv: list) -> str:
    return json.dumps({"script": script, "argv": argv}, sort_keys=True)


def recorded_script(signature: str) -> str:
    """The script path stored in daemon.args, which may differ from ours after a reinstall."""
    try:
        return str(json.loads(signature)["script"])
    except (ValueError, TypeError, KeyError):
        return ""


def is_our_daemon(pid: int, recorded: str = "") -> bool:
    """Match on the script *path*, so an upstream gpu-topd.py is never taken for ours."""
    if not pid_alive(pid):
        return False
    argv = read_argv(pid)
    scripts = {os.path.realpath(__file__), recorded} - {""}
    return "--foreground" in argv and any(arg in scripts for arg in argv)


def running_daemon():
    state = read_json(args_path(), {}) or {}
    pid = int(state.get("pid") or 0)
    signature = state.get("sig", "")
    if is_our_daemon(pid, recorded_script(signature)):
        return pid, signature
    return 0, ""


def stop_daemon(timeout: float = 3.0) -> bool:
    pid, _ = running_daemon()
    if not pid:
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not pid_alive(pid):
            return True
        time.sleep(0.05)
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
    return True


def ensure_daemon(options) -> int:
    ensure_dir(base_dir())
    touch_heartbeat()
    script = os.path.realpath(__file__)
    argv = child_arguments(options)
    signature = daemon_signature(script, argv)

    pid, current_signature = running_daemon()
    if pid and current_signature == signature:
        print(options.out)
        return 0
    if pid:
        if options.verbose:
            sys.stderr.write(f"arguments changed, restarting daemon {pid}\n")
        stop_daemon()

    ensure_dir(cache_dir())
    log = open(log_path(), "ab")
    try:
        process = subprocess.Popen(
            [sys.executable, script] + argv,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
            close_fds=True,
            cwd=os.path.expanduser("~"),
        )
    finally:
        log.close()

    write_json_atomic(args_path(), {"pid": process.pid, "sig": signature})
    print(options.out)
    return 0


def print_status(options) -> int:
    pid, signature = running_daemon()
    snapshot = read_json(options.out, {}) or {}
    age = ""
    if snapshot.get("ts"):
        age = f"{max(0.0, time.time() - snapshot['ts']):.1f}s ago"
    print(f"script     : {os.path.realpath(__file__)}")
    print(f"snapshot   : {options.out}")
    print(f"daemon     : {f'running pid={pid}' if pid else 'not running'}")
    print(f"arguments  : {signature or '-'}")
    print(f"last frame : {age or '-'}")
    if snapshot:
        print(f"state      : {'ok' if snapshot.get('ok') else snapshot.get('error', '?')}")
        for gpu in snapshot.get("gpus") or []:
            mem_label = "shared memory" if gpu["vram"].get("shared_only") else "VRAM"
            print(
                f"GPU [{gpu['id']}] : {gpu['name']} ({gpu['type']}, {gpu['backend']}) | "
                f"load {gpu['load']['gfx']}% | {mem_label} {gpu['vram']['used']}/{gpu['vram']['total']} MiB"
            )
            radeontop = gpu.get("radeontop")
            if radeontop:
                print(f"radeontop  : {'ok' if radeontop.get('available') else radeontop.get('error')}")
    return 0


def collect_once(options) -> int:
    """For debugging: sample two frames (deltas need two) and print the second one."""
    collector = MultiGpuCollector(
        interval=min(options.interval, 1.0),  # radeontop has to report within the wait below
        max_processes=options.max_processes,
    )
    try:
        collector.sample_once(force_rescan=True)
        started = time.monotonic()
        collector.wait_for_radeontop(2.5)
        time.sleep(max(0.0, 0.25 - (time.monotonic() - started)))
        snapshot = collector.sample_once(force_rescan=False)
    finally:
        collector.close()
    json.dump(snapshot, sys.stdout, ensure_ascii=False, indent=2)
    print()
    return 0 if snapshot.get("ok") else 1


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Collect AMD / Intel / NVIDIA GPU data for the Radeontop GPU Monitor Plasma widget",
    )
    parser.add_argument("--ensure", action="store_true", help="make sure the daemon is running (idempotent)")
    parser.add_argument("--foreground", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--stop", action="store_true", help="stop the daemon")
    parser.add_argument("--status", action="store_true", help="print the daemon state")
    parser.add_argument("--once", action="store_true", help="collect one frame and print it without writing files")
    parser.add_argument("--interval", type=float, default=1.0, help="snapshot interval in seconds")
    parser.add_argument("--max-processes", type=int, default=MAX_PROCESSES, help="maximum number of processes kept per GPU")
    parser.add_argument("--out", default=snapshot_path(), help="snapshot file path")
    parser.add_argument("--guard", action="store_true", help="exit when plasmashell is gone")
    parser.add_argument("--frames", type=int, default=0, help="exit after N frames (debugging)")
    parser.add_argument("--verbose", action="store_true", help="write debug messages to stderr")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    options = parse_args(argv)
    if options.interval <= 0:
        options.interval = 1.0

    if options.stop:
        stopped = stop_daemon()
        print("stopped" if stopped else "no running instance")
        return 0
    if options.status:
        return print_status(options)
    if options.ensure:
        return ensure_daemon(options)
    if options.once:
        return collect_once(options)
    return DaemonRunner(options).run()


if __name__ == "__main__":
    sys.exit(main())
