#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
"""Unit tests of the gpu-topd backend (no GPU and no real radeontop needed).

    python3 tests/test_backend.py
"""

import importlib.util
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(ROOT, "package", "contents", "scripts")
SCRIPT = os.path.join(SCRIPTS_DIR, "gpu-topd.py")

if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

spec = importlib.util.spec_from_file_location("gpu_topd", SCRIPT)
daemon = importlib.util.module_from_spec(spec)
sys.modules["gpu_topd"] = daemon
spec.loader.exec_module(daemon)

from gputop.discovery import discover_gpus, make_short_name  # noqa: E402
from gputop.fdinfo import FdinfoTracker, parse_fdinfo_text  # noqa: E402
from gputop.providers.amd import AmdProvider  # noqa: E402
from gputop.providers.intel import IntelProvider  # noqa: E402
from gputop.radeontop import (  # noqa: E402
    BLOCK_KEYS,
    METRIC_KEYS,
    RadeontopReader,
    parse_line,
    pci_bus,
)

LINE = (
    "1798106284.501724: bus 74, gpu 100.00%, ee 0.00%, vgt 0.00%, ta 99.17%, sx 0.00%, "
    "sh 0.00%, spi 100.00%, sc 0.00%, pa 0.00%, db 0.00%, cb 0.00%, vram 72.74% 2962.11mb, "
    "gtt 3.29% 672.43mb, mclk 100.00% 2.400ghz, sclk 100.05% 1.900ghz"
)

_FAKE_RADEONTOP = """#!{python}
import os, signal, sys, time
with open({log!r}, "a") as handle:
    handle.write("%d|%s|%s|%f\\n" % (
        os.getpid(), " ".join(sys.argv[1:]), os.environ.get("LC_ALL"), time.monotonic()))
mode = {mode!r}
if mode == "ignore-term":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
print("Dumping to -, until termination.", flush=True)
if mode == "crash":
    print("Can't find Radeon cards", flush=True)
    sys.exit(1)
line = {line!r}
print(line, flush=True)
while True:
    time.sleep(0.05)
    if mode == "stream":
        print(line, flush=True)
"""


def _write(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)


def _fake_radeontop(directory: str, mode: str = "stream", line: str = LINE):
    """Write a stand-in radeontop; return (path, log of its launches)."""
    path = os.path.join(directory, "radeontop")
    log = os.path.join(directory, "launches.log")
    _write(path, _FAKE_RADEONTOP.format(python=sys.executable, log=log, mode=mode, line=line))
    os.chmod(path, 0o755)
    return path, log


def _launches(log: str) -> list:
    try:
        with open(log, "r", encoding="utf-8") as handle:
            return [row.split("|") for row in handle.read().splitlines()]
    except OSError:
        return []


def _running(pid: int) -> bool:
    """True unless the process is gone (or only a zombie waiting for its reaper)."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as handle:
            raw = handle.read()
    except OSError:
        return False
    return raw[raw.rindex(b")") + 2 :].split()[0] not in (b"Z", b"X")


def _wait_until(condition, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def _build_mock_drm(root: str, amd_suspended: bool = False, intel_driver: str = "i915"):
    """Build a mock sysfs (AMD dGPU card0 + Intel iGPU card1) and pci.ids in a temp dir."""
    pci_ids = os.path.join(root, "pci.ids")
    _write(
        pci_ids,
        "1002  Advanced Micro Devices, Inc. [AMD/ATI]\n"
        "\t7550  Navi 48 [Radeon RX 9070/9070 XT/9070 GRE]\n"
        "8086  Intel Corporation\n"
        "\t7d67  Arrow Lake-S [Intel Graphics]\n",
    )

    # --- card0: AMD dGPU ---
    c0_dev = os.path.join(root, "drm", "card0", "device")
    _write(os.path.join(c0_dev, "vendor"), "0x1002\n")
    _write(os.path.join(c0_dev, "device"), "0x7550\n")
    _write(os.path.join(c0_dev, "subsystem_vendor"), "0x1efe\n")
    _write(os.path.join(c0_dev, "subsystem_device"), "0x0051\n")
    _write(os.path.join(c0_dev, "uevent"), "DRIVER=amdgpu\nPCI_SLOT_NAME=0000:04:00.0\n")
    _write(
        os.path.join(c0_dev, "power", "runtime_status"),
        "suspended\n" if amd_suspended else "active\n",
    )
    _write(os.path.join(c0_dev, "gpu_busy_percent"), "42\n")
    _write(os.path.join(c0_dev, "mem_busy_percent"), "11\n")
    _write(os.path.join(c0_dev, "mem_info_vram_total"), str(12224 * 1024 * 1024) + "\n")
    _write(os.path.join(c0_dev, "mem_info_vram_used"), str(3072 * 1024 * 1024) + "\n")
    _write(os.path.join(c0_dev, "mem_info_gtt_total"), str(16000 * 1024 * 1024) + "\n")
    _write(os.path.join(c0_dev, "mem_info_gtt_used"), str(256 * 1024 * 1024) + "\n")
    _write(os.path.join(c0_dev, "current_link_speed"), "32.0 GT/s PCIe\n")
    _write(os.path.join(c0_dev, "current_link_width"), "16\n")
    _write(os.path.join(c0_dev, "pp_dpm_sclk"), "0: 500Mhz \n1: 1600Mhz *\n2: 2340Mhz \n")
    _write(os.path.join(c0_dev, "pp_dpm_mclk"), "0: 96Mhz \n1: 875Mhz *\n")
    _write(os.path.join(c0_dev, "pp_dpm_fclk"), "0: 582Mhz *\n1: 2400Mhz \n")

    hw = os.path.join(c0_dev, "hwmon", "hwmon7")
    _write(os.path.join(hw, "temp1_label"), "edge\n")
    _write(os.path.join(hw, "temp1_input"), "45000\n")
    _write(os.path.join(hw, "temp1_crit"), "110000\n")
    _write(os.path.join(hw, "temp2_label"), "junction\n")
    _write(os.path.join(hw, "temp2_input"), "52000\n")
    _write(os.path.join(hw, "temp3_label"), "mem\n")
    _write(os.path.join(hw, "temp3_input"), "56000\n")
    _write(os.path.join(hw, "power1_average"), "28500000\n")
    _write(os.path.join(hw, "fan1_input"), "1200\n")
    _write(os.path.join(hw, "fan1_max"), "3200\n")
    _write(os.path.join(hw, "freq1_label"), "sclk\n")
    _write(os.path.join(hw, "freq1_input"), "1600000000\n")
    _write(os.path.join(hw, "freq2_label"), "mclk\n")
    _write(os.path.join(hw, "freq2_input"), "875000000\n")
    _write(os.path.join(hw, "in0_label"), "vddgfx\n")
    _write(os.path.join(hw, "in0_input"), "703\n")

    # --- card1: Intel iGPU ---
    c1_drm = os.path.join(root, "drm", "card1")
    c1_dev = os.path.join(c1_drm, "device")
    _write(os.path.join(c1_dev, "vendor"), "0x8086\n")
    _write(os.path.join(c1_dev, "device"), "0x7d67\n")
    _write(os.path.join(c1_dev, "uevent"), f"DRIVER={intel_driver}\nPCI_SLOT_NAME=0000:00:02.0\n")
    _write(os.path.join(c1_dev, "power", "runtime_status"), "active\n")

    if intel_driver == "xe":
        freq = os.path.join(c1_dev, "tile0", "gt0", "freq0")
        _write(os.path.join(freq, "act_freq"), "800\n")
        _write(os.path.join(freq, "max_freq"), "2200\n")
    else:
        gt0 = os.path.join(c1_drm, "gt", "gt0")
        _write(os.path.join(gt0, "rps_act_freq_mhz"), "550\n")
        _write(os.path.join(gt0, "rps_max_freq_mhz"), "2000\n")
        _write(os.path.join(gt0, "rc6_residency_ms"), "1000\n")

    # --- powercap RAPL uncore ---
    rapl = os.path.join(root, "powercap", "intel-rapl:0:1")
    _write(os.path.join(rapl, "name"), "uncore\n")
    _write(os.path.join(rapl, "energy_uj"), "10000000\n")

    # --- meminfo ---
    meminfo = os.path.join(root, "meminfo")
    _write(meminfo, "MemTotal:       33554432 kB\n")  # 32 GiB -> shared limit of 16 GiB (16384 MiB)

    return os.path.join(root, "drm"), pci_ids, os.path.join(root, "powercap"), meminfo


class DiscoveryTests(unittest.TestCase):
    def test_discover_and_order_dgpu_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            drm_root, pci_ids, _, _ = _build_mock_drm(tmp)
            devices = discover_gpus(drm_root=drm_root, pci_ids_paths=(pci_ids,))
            self.assertEqual(len(devices), 2)
            # dGPUs are listed before iGPUs
            self.assertEqual(devices[0].vendor, "amd")
            self.assertEqual(devices[0].gpu_type, "dGPU")
            self.assertEqual(devices[0].id, "0000:04:00.0")
            self.assertEqual(devices[0].short_name, "RX 9070")
            self.assertEqual(devices[1].vendor, "intel")
            self.assertEqual(devices[1].gpu_type, "iGPU")
            self.assertEqual(devices[1].id, "0000:00:02.0")
            self.assertEqual(devices[1].short_name, "Intel Graphics")

    def test_short_name_cleanup(self):
        self.assertEqual(make_short_name("amd", "Navi 48 [Radeon RX 9070/9070 XT/9070 GRE]"), "RX 9070")
        self.assertEqual(make_short_name("intel", "Arrow Lake-S [Intel Graphics]"), "Intel Graphics")


class FdinfoTests(unittest.TestCase):
    def test_dedup_and_engine_delta_with_capacity(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc_root = os.path.join(tmp, "proc")
            p100 = os.path.join(proc_root, "100")
            os.makedirs(os.path.join(p100, "fd"), exist_ok=True)
            os.makedirs(os.path.join(p100, "fdinfo"), exist_ok=True)
            _write(os.path.join(p100, "comm"), "browser\n")
            _write(os.path.join(p100, "cmdline"), "/usr/bin/browser\0--gpu")
            _write(os.path.join(p100, "stat"), "100 (browser) S 1 1 1 0\n")
            # Two fds of one drm-client-id (46) must be counted once
            os.symlink("/dev/dri/renderD128", os.path.join(p100, "fd", "10"))
            os.symlink("/dev/dri/renderD128", os.path.join(p100, "fd", "11"))

            fd_t1 = (
                "drm-driver:\ti915\n"
                "drm-client-id:\t46\n"
                "drm-pdev:\t0000:00:02.0\n"
                "drm-resident-system0:\t204800 KiB\n"
                "drm-engine-render:\t1000000000 ns\n"
                "drm-engine-video:\t2000000000 ns\n"
                "drm-engine-capacity-video:\t2\n"
            )
            _write(os.path.join(p100, "fdinfo", "10"), fd_t1)
            _write(os.path.join(p100, "fdinfo", "11"), fd_t1)

            # Noise: inherited a /dev/dri fd but uses no memory and no engine time
            p200 = os.path.join(proc_root, "200")
            os.makedirs(os.path.join(p200, "fd"), exist_ok=True)
            os.makedirs(os.path.join(p200, "fdinfo"), exist_ok=True)
            _write(os.path.join(p200, "comm"), "idle-child\n")
            os.symlink("/dev/dri/renderD128", os.path.join(p200, "fd", "3"))
            _write(
                os.path.join(p200, "fdinfo", "3"),
                "drm-driver:\ti915\ndrm-client-id:\t99\ndrm-pdev:\t0000:00:02.0\n"
                "drm-resident-system0:\t0\ndrm-engine-render:\t0 ns\n",
            )

            tracker = FdinfoTracker(proc_root=proc_root, rescan_interval=10.0)
            s1 = tracker.sample(now=100.0)
            self.assertIn("0000:00:02.0", s1)
            # 204800 KiB = 200 MiB; without deduplication it would be 400 MiB
            self.assertAlmostEqual(s1["0000:00:02.0"].total_gtt_mib, 200.0, places=1)
            self.assertEqual(len(s1["0000:00:02.0"].procs), 1)  # idle-child is filtered out

            # 1 s later: render +0.25 s (25%), video (capacity 2) +0.40 s (20%)
            fd_t2 = (
                "drm-driver:\ti915\n"
                "drm-client-id:\t46\n"
                "drm-pdev:\t0000:00:02.0\n"
                "drm-resident-system0:\t204800 KiB\n"
                "drm-engine-render:\t1250000000 ns\n"
                "drm-engine-video:\t2400000000 ns\n"
                "drm-engine-capacity-video:\t2\n"
            )
            _write(os.path.join(p100, "fdinfo", "10"), fd_t2)
            _write(os.path.join(p100, "fdinfo", "11"), fd_t2)

            s2 = tracker.sample(now=101.0)
            summary = s2["0000:00:02.0"]
            self.assertAlmostEqual(summary.total_gfx_pct, 25.0, places=1)
            self.assertAlmostEqual(summary.total_media_pct, 20.0, places=1)
            self.assertTrue(summary.has_engine_stats)

    def test_parse_amdgpu_fdinfo(self):
        raw = (
            "drm-driver:\tamdgpu\n"
            "drm-client-id:\t12\n"
            "drm-pdev:\t0000:04:00.0\n"
            "drm-resident-vram:\t512 MiB\n"
            "drm-resident-gtt:\t32 MiB\n"
            "drm-engine-gfx:\t500000 ns\n"
        )
        parsed = parse_fdinfo_text(123, raw)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.driver, "amdgpu")
        self.assertAlmostEqual(parsed.vram_mib, 512.0, places=1)
        self.assertAlmostEqual(parsed.gtt_mib, 32.0, places=1)


class ProviderTests(unittest.TestCase):
    def test_amd_provider_full_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            drm_root, pci_ids, _, _ = _build_mock_drm(tmp)
            devices = discover_gpus(drm_root=drm_root, pci_ids_paths=(pci_ids,))
            amd_dev = devices[0]
            snap = AmdProvider(amd_dev).collect(None, now=1.0, max_procs=10)
            self.assertEqual(snap["power_state"], "active")
            self.assertEqual(snap["load"]["gfx"], 42.0)
            self.assertEqual(snap["load"]["mem"], 11.0)
            self.assertEqual(snap["vram"]["total"], 12224.0)
            self.assertEqual(snap["vram"]["used"], 3072.0)
            self.assertFalse(snap["vram"]["shared_only"])
            self.assertEqual(snap["pcie"], "PCIe 5.0 ×16")
            self.assertEqual(snap["temp"]["edge"], 45.0)
            self.assertEqual(snap["temp"]["junction"], 52.0)
            self.assertEqual(snap["temp"]["mem"], 56.0)
            self.assertEqual(snap["power"]["avg"], 28.5)
            self.assertEqual(snap["fan"]["rpm"], 1200.0)
            self.assertEqual(snap["clk"]["sclk"], 1600.0)
            self.assertEqual(snap["clk"]["max"], 2340.0)
            self.assertEqual(snap["volt"], 703.0)

    def test_amd_suspended_zero_wake_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            drm_root, pci_ids, _, _ = _build_mock_drm(tmp, amd_suspended=True)
            devices = discover_gpus(drm_root=drm_root, pci_ids_paths=(pci_ids,))
            snap = AmdProvider(devices[0]).collect(None, now=1.0, max_procs=10)
            self.assertEqual(snap["power_state"], "suspended")
            self.assertEqual(snap["load"]["gfx"], 0.0)
            self.assertIsNone(snap["temp"]["edge"])
            self.assertIsNone(snap["power"]["avg"])

    def test_intel_i915_rc6_fallback_and_rapl(self):
        with tempfile.TemporaryDirectory() as tmp:
            drm_root, pci_ids, powercap_root, meminfo = _build_mock_drm(tmp, intel_driver="i915")
            devices = discover_gpus(drm_root=drm_root, pci_ids_paths=(pci_ids,))
            intel_dev = devices[1]
            provider = IntelProvider(intel_dev, powercap_root=powercap_root, meminfo_path=meminfo)

            # The first frame sets the baseline
            s1 = provider.collect(None, now=10.0, max_procs=10)
            self.assertTrue(s1["vram"]["shared_only"])
            self.assertEqual(s1["vram"]["total"], 16384.0)
            self.assertEqual(s1["clk"]["sclk"], 550.0)
            self.assertEqual(s1["clk"]["max"], 2000.0)
            self.assertIsNone(s1["power"]["avg"])

            # 1 s later: rc6 +700 ms -> 30% busy, RAPL +2.5 J -> 2.5 W
            _write(os.path.join(drm_root, "card1", "gt", "gt0", "rc6_residency_ms"), "1700\n")
            _write(os.path.join(powercap_root, "intel-rapl:0:1", "energy_uj"), "12500000\n")

            s2 = provider.collect(None, now=11.0, max_procs=10)
            self.assertAlmostEqual(s2["load"]["gfx"], 30.0, places=1)
            self.assertAlmostEqual(s2["power"]["avg"], 2.5, places=1)

    def test_intel_xe_freq_driver(self):
        with tempfile.TemporaryDirectory() as tmp:
            drm_root, pci_ids, powercap_root, meminfo = _build_mock_drm(tmp, intel_driver="xe")
            devices = discover_gpus(drm_root=drm_root, pci_ids_paths=(pci_ids,))
            intel_dev = devices[1]
            provider = IntelProvider(intel_dev, powercap_root=powercap_root, meminfo_path=meminfo)
            snap = provider.collect(None, now=10.0, max_procs=10)
            self.assertEqual(snap["driver"], "xe")
            self.assertEqual(snap["clk"]["sclk"], 800.0)
            self.assertEqual(snap["clk"]["max"], 2200.0)

    def test_multi_gpu_collector_independent_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            drm_root, _, _, _ = _build_mock_drm(tmp)
            proc_root = os.path.join(tmp, "proc")
            os.makedirs(proc_root, exist_ok=True)
            collector = daemon.MultiGpuCollector(
                interval=1.0, drm_root=drm_root, proc_root=proc_root, radeontop_binary=None
            )
            f1 = collector.sample_once(now=1.0)
            f2 = collector.sample_once(now=2.0)
            self.assertTrue(f2["ok"])
            self.assertEqual(f2["schema"], 2)
            self.assertEqual(len(f2["gpus"]), 2)
            self.assertEqual(len(f2["gpus"][0]["hist"]["gfx"]), 2)
            self.assertEqual(len(f2["gpus"][1]["hist"]["gfx"]), 2)
            collector.close()


class ParserTests(unittest.TestCase):
    def test_normal_line(self):
        sample = parse_line(LINE + "\n")
        self.assertEqual(set(sample["blocks"]), set(BLOCK_KEYS))
        self.assertEqual(set(sample), set(METRIC_KEYS) | {"blocks"})
        self.assertEqual(sample["blocks"]["gpu"], 100.0)
        self.assertEqual(sample["blocks"]["ta"], 99.17)
        self.assertEqual(sample["blocks"]["cb"], 0.0)
        self.assertEqual((sample["vram_pct"], sample["vram_mib"]), (72.74, 2962.11))
        self.assertEqual((sample["gtt_pct"], sample["gtt_mib"]), (3.29, 672.43))
        self.assertEqual((sample["mclk_pct"], sample["mclk_mhz"]), (100.0, 2400.0))
        self.assertEqual(sample["sclk_mhz"], 1900.0)

    def test_percentages_above_100_are_clamped(self):
        sample = parse_line(LINE.replace("gpu 100.00%", "gpu 101.67%"))
        self.assertEqual(sample["blocks"]["gpu"], 100.0)
        self.assertEqual(sample["sclk_pct"], 100.0)

    def test_missing_fields_are_none(self):
        sample = parse_line("12.5: bus 03, gpu 5.00%, ta 1.00%, vram 10.00% 100.00mb")
        self.assertEqual(sample["blocks"]["gpu"], 5.0)
        for key in ("ee", "vgt", "cb"):
            self.assertIsNone(sample["blocks"][key])
        for key in ("gtt_pct", "gtt_mib", "mclk_pct", "mclk_mhz", "sclk_mhz"):
            self.assertIsNone(sample[key])

    def test_banner_and_garbage(self):
        for text in (
            "Dumping to -, until termination.",
            "Volcando a -, hasta la terminaci\u00f3n.",
            "Can't find Radeon cards",
            "",
            "1.5: bus 74, ",
            "1.5: bus 74, gpu lots, vram nan% nanmb",
            "gpu 5.00%",
            "\x00\xff garbage, %%, 12",
        ):
            self.assertIsNone(parse_line(text), repr(text))

    def test_pci_bus(self):
        self.assertEqual(pci_bus("0000:74:00.0"), "74")
        self.assertEqual(pci_bus("0000:0a:00.0"), "0a")


class ReaderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def _reader(self, binary: str, **kwargs) -> RadeontopReader:
        reader = RadeontopReader("74", binary=binary, **kwargs)
        self.addCleanup(reader.close)
        return reader

    def test_defaults(self):
        self.assertEqual(RadeontopReader("74", interval=0.5).period, 1)
        self.assertEqual(RadeontopReader("74", interval=1.0).stale_after, 3.0)
        slow = RadeontopReader("74", interval=5.0)
        self.assertEqual((slow.period, slow.stale_after), (5, 15.0))

    def test_stream(self):
        binary, log = _fake_radeontop(self.tmp)
        reader = self._reader(binary)
        self.assertEqual(reader.sample(), (None, None))
        reader.poll()
        self.assertTrue(reader.wait_for_sample(5.0))
        reader.poll()  # a running child is left alone
        sample, age = reader.sample()
        self.assertEqual(sample["blocks"]["ta"], 99.17)
        self.assertLess(age, 1.0)
        self.assertIsNone(reader.error())
        self.assertEqual(len(_launches(log)), 1)
        _, args, lc_all, _ = _launches(log)[0]
        self.assertEqual(args, "-d - -i 1 -t 60 -b 74")
        self.assertEqual(lc_all, "C")

    def test_crash_restarts_with_backoff(self):
        binary, log = _fake_radeontop(self.tmp, mode="crash")
        reader = self._reader(binary, min_backoff=0.2, max_backoff=5.0)
        deadline = time.monotonic() + 1.8
        while time.monotonic() < deadline:
            reader.poll()
            time.sleep(0.01)
        starts = [float(row[3]) for row in _launches(log)]
        self.assertIn(len(starts), (3, 4))  # about 0, 0.2, 0.6 and 1.4 s
        self.assertGreaterEqual(starts[1] - starts[0], 0.19)
        self.assertGreaterEqual(starts[2] - starts[1], 0.39)
        self.assertEqual(reader.error(), "radeontop exited: Can't find Radeon cards")

    def test_backoff_is_capped(self):
        binary, _ = _fake_radeontop(self.tmp, mode="crash")
        reader = self._reader(binary, min_backoff=2.0, max_backoff=60.0)
        delays = []
        for _ in range(7):
            before = reader._backoff
            reader._delay_restart(0.0)
            delays.append(before)
        self.assertEqual(delays, [2.0, 4.0, 8.0, 16.0, 32.0, 60.0, 60.0])

    def test_missing_binary_is_reported_and_rechecked(self):
        binary = os.path.join(self.tmp, "radeontop")
        reader = self._reader(binary, missing_recheck=0.1)
        reader.poll()
        self.assertIsNone(reader.pid)
        self.assertEqual(reader.error(), "radeontop is not installed")
        self.assertFalse(reader.wait_for_sample(5.0))  # returns at once

        _fake_radeontop(self.tmp)  # "install" it
        time.sleep(0.15)
        reader.poll()
        self.assertTrue(reader.wait_for_sample(5.0))
        self.assertIsNone(reader.error())

    def test_stale_sample_is_unavailable(self):
        binary, _ = _fake_radeontop(self.tmp, mode="once")
        reader = self._reader(binary, stale_after=0.2)
        reader.poll()
        self.assertTrue(reader.wait_for_sample(5.0))
        self.assertIsNotNone(reader.fresh_sample())
        time.sleep(0.3)
        self.assertIsNone(reader.fresh_sample())
        self.assertIn("not producing data", reader.error())

    def test_close_leaves_no_process(self):
        binary, log = _fake_radeontop(self.tmp)
        reader = self._reader(binary)
        reader.poll()
        self.assertTrue(reader.wait_for_sample(5.0))
        pid = reader.pid
        reader.close()
        self.assertFalse(os.path.exists(f"/proc/{pid}"))  # reaped, not even a zombie
        reader.poll()
        self.assertIsNone(reader.pid)
        self.assertEqual(len(_launches(log)), 1)

    def test_close_kills_a_child_that_ignores_sigterm(self):
        binary, _ = _fake_radeontop(self.tmp, mode="ignore-term")
        reader = self._reader(binary)
        reader.poll()
        self.assertTrue(reader.wait_for_sample(5.0))
        pid = reader.pid
        reader.close()
        self.assertFalse(os.path.exists(f"/proc/{pid}"))

    def test_child_dies_when_parent_is_sigkilled(self):
        # "once" never writes again, so only PR_SET_PDEATHSIG (not SIGPIPE) can end it
        binary, _ = _fake_radeontop(self.tmp, mode="once")
        code = (
            "import sys, time\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from gputop.radeontop import RadeontopReader\n"
            "reader = RadeontopReader('74', binary=sys.argv[2])\n"
            "reader.poll()\n"
            "assert reader.wait_for_sample(5.0)\n"
            "print(reader.pid, flush=True)\n"
            "time.sleep(30)\n"
        )
        parent = subprocess.Popen(
            [sys.executable, "-B", "-c", code, SCRIPTS_DIR, binary], stdout=subprocess.PIPE
        )
        child = 0
        try:
            child = int(parent.stdout.readline())
            self.assertTrue(_running(child))
            parent.kill()
            parent.wait(timeout=5)
            self.assertTrue(_wait_until(lambda: not _running(child)), "radeontop outlived the daemon")
        finally:
            parent.kill()
            parent.wait(timeout=5)
            parent.stdout.close()
            if child and _running(child):
                os.kill(child, signal.SIGKILL)


class CollectorRadeontopTests(unittest.TestCase):
    STATUS_KEYS = {"available", "error", "blocks"} | set(METRIC_KEYS)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.proc_root = os.path.join(self.tmp, "proc")
        os.makedirs(self.proc_root)

    def _collector(self, drm_root: str, binary):
        collector = daemon.MultiGpuCollector(
            drm_root=drm_root, proc_root=self.proc_root, radeontop_binary=binary
        )
        self.addCleanup(collector.close)
        return collector

    def _two_frames(self, collector):
        collector.sample_once()
        collector.wait_for_radeontop(5.0)
        frame = collector.sample_once()
        return {gpu["vendor"]: gpu for gpu in frame["gpus"]}

    def test_contract_with_radeontop(self):
        drm_root = _build_mock_drm(self.tmp)[0]
        line = LINE.replace("gpu 100.00%", "gpu 87.34%")
        binary, log = _fake_radeontop(self.tmp, line=line)
        gpus = self._two_frames(self._collector(drm_root, binary))

        self.assertIsNone(gpus["intel"]["radeontop"])
        status = gpus["amd"]["radeontop"]
        self.assertEqual(set(status), self.STATUS_KEYS)
        self.assertEqual(set(status["blocks"]), set(BLOCK_KEYS))
        self.assertIs(status["available"], True)
        self.assertIsNone(status["error"])
        self.assertEqual(status["vram_mib"], 2962.11)
        self.assertEqual(gpus["amd"]["load"]["gfx"], 87.3)
        self.assertEqual(gpus["amd"]["clk"]["sclk"], 1900.0)
        self.assertEqual(gpus["amd"]["clk"]["mclk"], 2400.0)
        self.assertEqual(gpus["amd"]["clk"]["max"], 2340.0)
        self.assertEqual(gpus["amd"]["vram"]["used"], 3072.0)  # still from sysfs
        hist = gpus["amd"]["hist"]
        self.assertEqual({len(hist["gfx"]), len(hist["vram"]), len(hist["gtt"])}, {2})
        self.assertEqual(hist["gtt"][-1], 1.6)  # 256 of 16000 MiB
        self.assertEqual(len(gpus["intel"]["hist"]["gtt"]), 2)
        self.assertEqual([row[1].split()[-1] for row in _launches(log)], ["04"])

    def test_contract_without_radeontop_falls_back_to_sysfs(self):
        drm_root = _build_mock_drm(self.tmp)[0]
        for binary, error in (
            (os.path.join(self.tmp, "no-such-radeontop"), "radeontop is not installed"),
            (None, "radeontop is disabled"),
        ):
            gpu = self._two_frames(self._collector(drm_root, binary))["amd"]
            status = gpu["radeontop"]
            self.assertEqual(set(status), self.STATUS_KEYS)
            self.assertIs(status["available"], False)
            self.assertEqual(status["error"], error)
            self.assertEqual(status["blocks"], dict.fromkeys(BLOCK_KEYS))
            self.assertTrue(all(status[key] is None for key in METRIC_KEYS))
            self.assertEqual(gpu["load"]["gfx"], 42.0)
            self.assertEqual(gpu["clk"]["sclk"], 1600.0)
            self.assertEqual(gpu["clk"]["mclk"], 875.0)

    def test_suspended_gpu_never_spawns_radeontop(self):
        drm_root = _build_mock_drm(self.tmp, amd_suspended=True)[0]
        binary, log = _fake_radeontop(self.tmp)
        collector = self._collector(drm_root, binary)
        gpu = self._two_frames(collector)["amd"]
        self.assertIsNone(collector.providers["0000:04:00.0"].radeontop.pid)
        self.assertEqual(_launches(log), [])
        self.assertIs(gpu["radeontop"]["available"], False)
        self.assertEqual(gpu["radeontop"]["error"], "GPU is runtime-suspended")

    def test_suspending_stops_radeontop_and_resuming_restarts_it(self):
        drm_root = _build_mock_drm(self.tmp)[0]
        status = os.path.join(drm_root, "card0", "device", "power", "runtime_status")
        binary, log = _fake_radeontop(self.tmp)
        collector = self._collector(drm_root, binary)
        self._two_frames(collector)
        reader = collector.providers["0000:04:00.0"].radeontop
        pid = reader.pid

        _write(status, "suspended\n")
        gpu = self._two_frames(collector)["amd"]
        self.assertIsNone(reader.pid)
        self.assertFalse(os.path.exists(f"/proc/{pid}"))
        self.assertIs(gpu["radeontop"]["available"], False)

        _write(status, "active\n")
        gpu = self._two_frames(collector)["amd"]
        self.assertIs(gpu["radeontop"]["available"], True)
        self.assertEqual(len(_launches(log)), 2)

    def test_status_command_does_not_spawn_radeontop(self):
        _, log = _fake_radeontop(self.tmp)
        env = dict(
            os.environ,
            PATH=self.tmp + os.pathsep + os.environ.get("PATH", ""),
            XDG_RUNTIME_DIR=self.tmp,
        )
        result = subprocess.run(
            [sys.executable, "-B", SCRIPT, "--status"], env=env, capture_output=True, text=True, timeout=10
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not running", result.stdout)
        self.assertEqual(_launches(log), [])


class ApuTests(unittest.TestCase):
    def _discover_amd(self, apu: bool):
        """An AMD GPU on bus 74 with a 4 GiB VRAM carve-out, like the Radeon 660M."""
        with tempfile.TemporaryDirectory() as tmp:
            drm_root, pci_ids, _, _ = _build_mock_drm(tmp)
            device = os.path.join(drm_root, "card0", "device")
            _write(os.path.join(device, "uevent"), "DRIVER=amdgpu\nPCI_SLOT_NAME=0000:74:00.0\n")
            _write(os.path.join(device, "mem_info_vram_total"), str(4096 * 1024 * 1024))
            if apu:
                _write(os.path.join(device, "hwmon", "hwmon7", "in1_label"), "vddnb\n")
                _write(os.path.join(device, "hwmon", "hwmon7", "in1_input"), "900\n")
            devices = discover_gpus(drm_root=drm_root, pci_ids_paths=(pci_ids,))
            amd = next(dev for dev in devices if dev.vendor == "amd")
            return amd, AmdProvider(amd).collect(None, now=1.0, max_procs=10)

    def test_apu_is_an_igpu_without_pcie_link(self):
        device, snap = self._discover_amd(apu=True)
        self.assertEqual(device.gpu_type, "iGPU")
        self.assertEqual(snap["pcie"], "")
        self.assertEqual(snap["volt"], 703.0)

    def test_without_vddnb_the_old_heuristics_apply(self):
        device, snap = self._discover_amd(apu=False)
        self.assertEqual(device.gpu_type, "dGPU")
        self.assertEqual(snap["pcie"], "PCIe 5.0 \u00d716")


class InstanceTests(unittest.TestCase):
    def test_only_our_script_path_is_our_daemon(self):
        with tempfile.TemporaryDirectory() as tmp:
            upstream = os.path.join(tmp, "org.hao.gputop", "contents", "scripts", "gpu-topd.py")
            _write(upstream, "import time\nprint('up', flush=True)\ntime.sleep(30)\n")
            process = subprocess.Popen(
                [sys.executable, "-B", upstream, "--foreground"], stdout=subprocess.PIPE
            )
            try:
                process.stdout.readline()
                self.assertFalse(daemon.is_our_daemon(process.pid))
                self.assertFalse(daemon.is_our_daemon(process.pid, SCRIPT + ".other"))
                # a daemon we recorded ourselves stays ours after the script has moved
                self.assertTrue(daemon.is_our_daemon(process.pid, upstream))
                self.assertEqual(
                    daemon.recorded_script(daemon.daemon_signature(upstream, [])), upstream
                )
                self.assertEqual(daemon.recorded_script("not json"), "")
            finally:
                process.kill()
                process.wait(timeout=5)
                process.stdout.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
