# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
"""自动发现系统中的 AMD / Intel / NVIDIA DRM GPU，并解析型号名称。"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .sysfs_utils import read_int, read_text

VENDOR_IDS = {
    "0x1002": "amd",
    "0x8086": "intel",
    "0x10de": "nvidia",
}

VENDOR_LABELS = {
    "amd": "AMD",
    "intel": "Intel",
    "nvidia": "NVIDIA",
}

DEFAULT_PCI_IDS_PATHS = (
    "/usr/share/hwdata/pci.ids",
    "/usr/share/misc/pci.ids",
    "/usr/share/pci.ids",
)

_CARD_RE = re.compile(r"^card(\d+)$")


@dataclass
class GpuDevice:
    id: str                 # 稳定标识：PCI 地址（如 0000:04:00.0）
    vendor: str             # amd / intel / nvidia
    driver: str             # amdgpu / i915 / xe / nvidia
    pci: str                # 0000:04:00.0
    card_name: str          # card0
    card_path: str          # /dev/dri/card0
    drm_dir: str            # /sys/class/drm/card0
    device_dir: str         # /sys/class/drm/card0/device
    vendor_hex: str         # 1002
    device_hex: str         # 7550
    subsys_vendor_hex: str  # 1efe
    subsys_device_hex: str  # 0051
    name: str               # 完整可读名称
    short_name: str         # 顶部切换条简短名称
    gpu_type: str           # dGPU / iGPU


def _parse_uevent(path: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    raw = read_text(path)
    if not raw:
        return out
    for line in raw.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def lookup_pci_name(
    vendor_hex: str,
    device_hex: str,
    subsys_vendor_hex: str = "",
    subsys_device_hex: str = "",
    pci_ids_paths: Tuple[str, ...] = DEFAULT_PCI_IDS_PATHS,
) -> Tuple[str, str]:
    """从系统 pci.ids 查找 (vendor_name, device_name)，无需调用 lspci。"""
    v_target = vendor_hex.lower().lstrip("0x").zfill(4)
    d_target = device_hex.lower().lstrip("0x").zfill(4)
    sv_target = subsys_vendor_hex.lower().lstrip("0x").zfill(4) if subsys_vendor_hex else ""
    sd_target = subsys_device_hex.lower().lstrip("0x").zfill(4) if subsys_device_hex else ""

    ids_file = None
    for candidate in pci_ids_paths:
        if os.path.isfile(candidate):
            ids_file = candidate
            break
    if not ids_file:
        return "", ""

    vendor_name = ""
    device_name = ""
    subsys_name = ""
    in_vendor = False
    in_device = False

    try:
        with open(ids_file, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line or line.startswith("#"):
                    continue
                if line.startswith("C "):
                    break
                if not line.startswith("\t"):
                    if in_vendor:
                        break
                    parts = line.strip().split(None, 1)
                    if len(parts) == 2 and parts[0].lower() == v_target:
                        vendor_name = parts[1].strip()
                        in_vendor = True
                elif in_vendor and not line.startswith("\t\t"):
                    if in_device:
                        break
                    parts = line.strip().split(None, 1)
                    if len(parts) == 2 and parts[0].lower() == d_target:
                        device_name = parts[1].strip()
                        in_device = True
                elif in_device and line.startswith("\t\t") and sv_target and sd_target:
                    parts = line.strip().split(None, 2)
                    if len(parts) == 3 and parts[0].lower() == sv_target and parts[1].lower() == sd_target:
                        subsys_name = parts[2].strip()
                        break
    except OSError:
        return "", ""

    return vendor_name, subsys_name or device_name


def make_short_name(vendor: str, full_name: str) -> str:
    """生成适合弹窗顶部切换条的简短显卡名（控制在 ~16 字符以内）。"""
    # pci.ids 常见格式："Navi 48 [Radeon RX 9070/9070 XT/9070 GRE]" -> 提取方括号内型号
    bracket = re.search(r"\[([^\]]+)\]", full_name)
    text = bracket.group(1).strip() if bracket else full_name.strip()

    # 若含斜杠列举多个兄弟型号（如 "Radeon RX 9070/9070 XT/9070 GRE"），只保留第一个
    if "/" in text:
        text = text.split("/", 1)[0].strip()

    # 去掉常见冗余前缀
    for prefix in (
        "Advanced Micro Devices, Inc. ",
        "Intel Corporation ",
        "NVIDIA Corporation ",
        "AMD/ATI ",
        "AMD ",
        "Radeon ",
        "GeForce ",
    ):
        if text.startswith(prefix) and len(text) > len(prefix) + 2:
            text = text[len(prefix) :].strip()

    if not text:
        text = f"{VENDOR_LABELS.get(vendor, vendor.upper())} GPU"
    if len(text) > 18:
        text = text[:17].rstrip() + "…"
    return text


def format_display_name(vendor: str, pci_device_name: str, product_name: Optional[str] = None) -> str:
    """整理成弹窗头部展示的完整名称。"""
    if product_name:
        return product_name
    if pci_device_name:
        bracket = re.search(r"\[([^\]]+)\]", pci_device_name)
        prefix = VENDOR_LABELS.get(vendor, vendor.upper())
        if bracket:
            inner = bracket.group(1).strip()
            if inner.lower().startswith(prefix.lower()):
                return inner
            return f"{prefix} {inner}"
        if pci_device_name.lower().startswith(prefix.lower()):
            return pci_device_name
        return f"{prefix} {pci_device_name}"
    return f"{VENDOR_LABELS.get(vendor, vendor.upper())} GPU"


def detect_gpu_type(vendor: str, pci: str, device_dir: str) -> str:
    """区分独立显卡（dGPU）与集成核显（iGPU）。"""
    if vendor == "amd":
        vram_total = read_int(os.path.join(device_dir, "mem_info_vram_total"))
        # 独立 AMD 显卡通常拥有 >= 2 GiB 专用显存且不在 0000:00:0x 集成总线位置
        if vram_total is not None and vram_total >= 2 * 1024 * 1024 * 1024:
            if not pci.startswith("0000:00:"):
                return "dGPU"
        if pci.startswith("0000:00:"):
            return "iGPU"
        return "dGPU"

    if vendor == "intel":
        # Intel 核显固定位于根总线 0000:00:02.0；Arc 独显挂在独立 PCIe 总线上且有本地显存
        if pci.startswith("0000:00:"):
            return "iGPU"
        return "dGPU"

    if vendor == "nvidia":
        return "dGPU"

    return "dGPU"


def discover_gpus(
    drm_root: str = "/sys/class/drm",
    pci_ids_paths: Tuple[str, ...] = DEFAULT_PCI_IDS_PATHS,
) -> List[GpuDevice]:
    """扫描 /sys/class/drm，返回按 dGPU 优先、PCI 地址升序排列的 GPU 列表。"""
    try:
        entries = os.listdir(drm_root)
    except OSError:
        return []

    found: Dict[str, GpuDevice] = {}
    for entry in sorted(entries):
        if not _CARD_RE.match(entry):
            continue
        drm_dir = os.path.join(drm_root, entry)
        device_dir = os.path.join(drm_dir, "device")
        if not os.path.isdir(device_dir):
            continue

        vendor_raw = (read_text(os.path.join(device_dir, "vendor")) or "").lower()
        vendor = VENDOR_IDS.get(vendor_raw)
        if not vendor:
            continue

        uevent = _parse_uevent(os.path.join(device_dir, "uevent"))
        driver = uevent.get("DRIVER", "")
        if not driver:
            driver_link = os.path.join(device_dir, "driver")
            if os.path.islink(driver_link):
                driver = os.path.basename(os.readlink(driver_link))

        pci = uevent.get("PCI_SLOT_NAME", "") or os.path.basename(os.path.realpath(device_dir))
        if not pci or pci in found:
            continue

        device_raw = (read_text(os.path.join(device_dir, "device")) or "").lower()
        subsys_v_raw = (read_text(os.path.join(device_dir, "subsystem_vendor")) or "").lower()
        subsys_d_raw = (read_text(os.path.join(device_dir, "subsystem_device")) or "").lower()

        vendor_hex = vendor_raw.replace("0x", "")
        device_hex = device_raw.replace("0x", "")
        subsys_v_hex = subsys_v_raw.replace("0x", "")
        subsys_d_hex = subsys_d_raw.replace("0x", "")

        _, pci_dev_name = lookup_pci_name(
            vendor_hex, device_hex, subsys_v_hex, subsys_d_hex, pci_ids_paths=pci_ids_paths
        )
        # 注意：AMD 某些内核会在 device/product_name 暴露型号，但也可能为空
        product_name = read_text(os.path.join(device_dir, "product_name"))
        display_name = format_display_name(vendor, pci_dev_name, product_name)
        short_name = make_short_name(vendor, pci_dev_name or display_name)
        gpu_type = detect_gpu_type(vendor, pci, device_dir)

        found[pci] = GpuDevice(
            id=pci,
            vendor=vendor,
            driver=driver,
            pci=pci,
            card_name=entry,
            card_path=f"/dev/dri/{entry}",
            drm_dir=drm_dir,
            device_dir=device_dir,
            vendor_hex=vendor_hex,
            device_hex=device_hex,
            subsys_vendor_hex=subsys_v_hex,
            subsys_device_hex=subsys_d_hex,
            name=display_name,
            short_name=short_name,
            gpu_type=gpu_type,
        )

    devices = list(found.values())
    # dGPU 优先，同类型按 PCI 地址升序，保证默认选中稳定
    devices.sort(key=lambda dev: (0 if dev.gpu_type == "dGPU" else 1, dev.pci))
    return devices
