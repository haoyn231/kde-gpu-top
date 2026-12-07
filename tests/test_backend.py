#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
"""gpu-topd 多厂商零负担后端单元测试（不需要真实显卡，也不依赖外部工具）。

    python3 tests/test_backend.py
"""

import importlib.util
import os
import sys
import tempfile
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


def _write(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)


def _build_mock_drm(root: str, amd_suspended: bool = False, intel_driver: str = "i915"):
    """在临时目录构建模拟的 AMD dGPU (card0) + Intel iGPU (card1) sysfs 与 pci.ids。"""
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
    _write(meminfo, "MemTotal:       33554432 kB\n")  # 32 GiB -> 共享上限 16 GiB (16384 MiB)

    return os.path.join(root, "drm"), pci_ids, os.path.join(root, "powercap"), meminfo


class DiscoveryTests(unittest.TestCase):
    def test_discover_and_order_dgpu_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            drm_root, pci_ids, _, _ = _build_mock_drm(tmp)
            devices = discover_gpus(drm_root=drm_root, pci_ids_paths=(pci_ids,))
            self.assertEqual(len(devices), 2)
            # dGPU 排在 iGPU 前面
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
            # 两个 fd 指向同一个 drm-client-id: 46，必须去重不能翻倍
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

            # 噪音进程：继承了 /dev/dri fd 但 0 显存 0 算力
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
            # 204800 KiB = 200 MiB，去重后不能是 400 MiB
            self.assertAlmostEqual(s1["0000:00:02.0"].total_gtt_mib, 200.0, places=1)
            self.assertEqual(len(s1["0000:00:02.0"].procs), 1)  # idle-child 被过滤

            # 1 秒后：render 增加了 0.25s (25%)，video (capacity=2) 增加了 0.40s (20%)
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

            # 第一帧建立基线
            s1 = provider.collect(None, now=10.0, max_procs=10)
            self.assertTrue(s1["vram"]["shared_only"])
            self.assertEqual(s1["vram"]["total"], 16384.0)
            self.assertEqual(s1["clk"]["sclk"], 550.0)
            self.assertEqual(s1["clk"]["max"], 2000.0)
            self.assertIsNone(s1["power"]["avg"])

            # 1 秒后：rc6 增加 700ms -> busy = 30%，RAPL 增加 2.5J -> 2.5W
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
            collector = daemon.MultiGpuCollector(interval=1.0, drm_root=drm_root, proc_root=proc_root)
            f1 = collector.sample_once(now=1.0)
            f2 = collector.sample_once(now=2.0)
            self.assertTrue(f2["ok"])
            self.assertEqual(f2["schema"], 2)
            self.assertEqual(len(f2["gpus"]), 2)
            self.assertEqual(len(f2["gpus"][0]["hist"]["gfx"]), 2)
            self.assertEqual(len(f2["gpus"][1]["hist"]["gfx"]), 2)
            collector.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
