#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
"""gpu-topd —— 为 KDE Plasma 6 多显卡监视器（org.hao.gputop）供给零负担数据的采集守护进程。

核心特性：
- 零外部 CLI 依赖、零子进程 fork：AMD 与 Intel 均直接读内核 sysfs / hwmon / RAPL / DRM fdinfo。
- D3 休眠零唤醒：读取硬件传感器前先查 power/runtime_status，不唤醒休眠独显。
- 单进程多卡聚合：一次采集所有发现的 GPU，每张卡独立维护 60 帧历史曲线，弹窗切卡零延迟。
- 原子写盘：先写同目录临时文件再 os.replace，QML 端用 `cat` 读取永远拿到完整 JSON。

行为约定：
    --ensure      幂等启动。参数没变只打印快照路径；参数变了会重启旧实例。
    --foreground  前台运行采集循环（一般由 --ensure 拉起）。
    --stop        停止正在运行的实例。
    --status      打印实例状态，便于排障。
    --once        采集一帧写到标准输出，不落盘，方便手工验证。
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

# 允许从任意工作目录直接执行该脚本时导入同目录下的 gputop 包
SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from gputop.discovery import GpuDevice, discover_gpus
from gputop.fdinfo import FdinfoTracker
from gputop.providers import AmdProvider, GpuProvider, IntelProvider, NvidiaProvider

APP_NAME = "kde-gpu-top"
SCHEMA_VERSION = 2
HISTORY_LEN = 60          # 每张卡保留最近 60 帧，供弹窗迷你曲线使用
MAX_PROCESSES = 64        # 每张卡快照里最多保留多少个进程
GUARD_INTERVAL = 5.0      # 检查 plasmashell / 心跳的间隔
HEARTBEAT_TIMEOUT = 90.0  # 小组件多久没来 --ensure 就认为已被移除
REDISCOVER_INTERVAL = 30.0  # 每 30 秒重新检查一次 DRM 设备（支持热插拔 eGPU）


# --------------------------------------------------------------------------- #
# 路径与文件工具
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


def read_cmdline(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as handle:
            return handle.read(4096).replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError:
        return ""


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
# 多卡采集聚合器
# --------------------------------------------------------------------------- #
def create_provider(device: GpuDevice) -> Optional[GpuProvider]:
    if device.vendor == "amd":
        return AmdProvider(device)
    if device.vendor == "intel":
        return IntelProvider(device)
    if device.vendor == "nvidia" and NvidiaProvider.SUPPORTED:
        return NvidiaProvider(device)
    return None


class MultiGpuCollector:
    """负责全部 GPU 的发现、零负担采集与独立历史序列维护。"""

    def __init__(
        self,
        interval: float = 1.0,
        max_processes: int = MAX_PROCESSES,
        drm_root: str = "/sys/class/drm",
        proc_root: str = "/proc",
    ):
        self.interval = max(0.5, float(interval))
        self.max_processes = max(1, int(max_processes))
        self.drm_root = drm_root
        self.fdinfo = FdinfoTracker(proc_root=proc_root)
        self.providers: Dict[str, GpuProvider] = {}
        self.ordered_ids: List[str] = []
        self.gfx_history: Dict[str, deque] = {}
        self.vram_history: Dict[str, deque] = {}
        self._last_discover: float = 0.0

    def refresh_devices(self, now: Optional[float] = None) -> None:
        ts = time.monotonic() if now is None else now
        devices = discover_gpus(drm_root=self.drm_root)
        new_ids: List[str] = []
        active_set = set()

        for dev in devices:
            if dev.id not in self.providers:
                provider = create_provider(dev)
                if provider is None:
                    continue
                self.providers[dev.id] = provider
                self.gfx_history.setdefault(dev.id, deque(maxlen=HISTORY_LEN))
                self.vram_history.setdefault(dev.id, deque(maxlen=HISTORY_LEN))
            else:
                self.providers[dev.id].device = dev
            new_ids.append(dev.id)
            active_set.add(dev.id)

        # 清理已拔出的设备
        for stale_id in list(self.providers.keys()):
            if stale_id not in active_set:
                self.providers.pop(stale_id).close()
                self.gfx_history.pop(stale_id, None)
                self.vram_history.pop(stale_id, None)

        self.ordered_ids = new_ids
        self._last_discover = ts

    def sample_once(self, now: Optional[float] = None, force_rescan: bool = False) -> dict:
        mono = time.monotonic() if now is None else now
        if not self.ordered_ids or (mono - self._last_discover) >= REDISCOVER_INTERVAL:
            self.refresh_devices(mono)

        if not self.ordered_ids:
            return error_snapshot(
                "未检测到受支持的 GPU",
                "确认 amdgpu / i915 / xe 内核驱动已加载：ls /sys/class/drm",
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
            vram_pct = (
                round(snap["vram"]["used"] / snap["vram"]["total"] * 100.0, 1)
                if snap["vram"]["total"] > 0
                else 0.0
            )
            vram_hist.append(vram_pct)
            snap["hist"] = {
                "gfx": list(gfx_hist),
                "vram": list(vram_hist),
            }
            gpu_snapshots.append(snap)

        return {
            "schema": SCHEMA_VERSION,
            "ok": True,
            "ts": time.time(),
            "interval": self.interval,
            "gpus": gpu_snapshots,
        }

    def close(self) -> None:
        for provider in self.providers.values():
            provider.close()
        self.providers.clear()


# --------------------------------------------------------------------------- #
# 守护进程主循环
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
        self.log(f"收到信号 {signum}，准备退出")
        self.stop.set()

    def run(self) -> int:
        ensure_dir(os.path.dirname(self.options.out))
        ensure_dir(base_dir())
        ensure_dir(cache_dir())

        lock_handle = open(lock_path(), "a+")
        try:
            fcntl.flock(lock_handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.log("另一个实例已持有锁，退出")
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
                        self.log("plasmashell 已退出，守护进程退出")
                        break
                    if heartbeat_age() > HEARTBEAT_TIMEOUT:
                        self.log(f"超过 {HEARTBEAT_TIMEOUT:.0f} 秒没有心跳，小组件可能已被移除，退出")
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
# 实例管理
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


def is_our_daemon(pid: int) -> bool:
    if not pid_alive(pid):
        return False
    cmdline = read_cmdline(pid)
    return "gpu-topd.py" in cmdline and "--foreground" in cmdline


def running_daemon():
    state = read_json(args_path(), {}) or {}
    pid = int(state.get("pid") or 0)
    if is_our_daemon(pid):
        return pid, state.get("sig", "")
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
            sys.stderr.write(f"参数变化，重启守护进程 {pid}\n")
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
        age = f"{max(0.0, time.time() - snapshot['ts']):.1f}s 前"
    print(f"脚本      : {os.path.realpath(__file__)}")
    print(f"快照文件  : {options.out}")
    print(f"守护进程  : {f'运行中 pid={pid}' if pid else '未运行'}")
    print(f"参数      : {signature or '-'}")
    print(f"最近一帧  : {age or '-'}")
    if snapshot:
        print(f"状态      : {'ok' if snapshot.get('ok') else snapshot.get('error', '?')}")
        for gpu in snapshot.get("gpus") or []:
            mem_label = "共享" if gpu["vram"].get("shared_only") else "显存"
            print(
                f"GPU [{gpu['id']}] : {gpu['name']} ({gpu['type']}, {gpu['backend']}) | "
                f"负载 {gpu['load']['gfx']}% | {mem_label} {gpu['vram']['used']}/{gpu['vram']['total']} MiB"
            )
    return 0


def collect_once(options) -> int:
    """调试用：采两帧（间隔 0.25s 以算出 RC6 与引擎增量），打印第二帧到 stdout。"""
    collector = MultiGpuCollector(
        interval=options.interval,
        max_processes=options.max_processes,
    )
    try:
        collector.sample_once(force_rescan=True)
        time.sleep(0.25)
        snapshot = collector.sample_once(force_rescan=False)
    finally:
        collector.close()
    json.dump(snapshot, sys.stdout, ensure_ascii=False, indent=2)
    print()
    return 0 if snapshot.get("ok") else 1


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="为 KDE Plasma 多显卡监视器零负担采集 AMD / Intel / NVIDIA GPU 数据",
    )
    parser.add_argument("--ensure", action="store_true", help="确保守护进程在运行（幂等）")
    parser.add_argument("--foreground", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--stop", action="store_true", help="停止守护进程")
    parser.add_argument("--status", action="store_true", help="打印守护进程状态")
    parser.add_argument("--once", action="store_true", help="采集一帧并打印，不落盘")
    parser.add_argument("--interval", type=float, default=1.0, help="快照写入间隔（秒）")
    parser.add_argument("--max-processes", type=int, default=MAX_PROCESSES, help="每张卡保留的进程数上限")
    parser.add_argument("--out", default=snapshot_path(), help="快照文件路径")
    parser.add_argument("--guard", action="store_true", help="plasmashell 退出后自动结束")
    parser.add_argument("--frames", type=int, default=0, help="采集 N 帧后退出（调试）")
    parser.add_argument("--verbose", action="store_true", help="输出调试日志到 stderr")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    options = parse_args(argv)
    if options.interval <= 0:
        options.interval = 1.0

    if options.stop:
        stopped = stop_daemon()
        print("已停止" if stopped else "没有运行中的实例")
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
