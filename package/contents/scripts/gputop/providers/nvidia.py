# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
"""NVIDIA collector (reserved for a later phase: call libnvidia-ml.so.1 through ctypes).

Design rules for that phase:
1. Load the driver's libnvidia-ml.so.1 (NVML) in-process with ctypes; never fork nvidia-smi.
2. Check device/power/runtime_status before each sample and never call NVML while suspended,
   so sleeping Optimus / Prime laptop GPUs are not woken.
3. Only the skeleton exists for now; disabled, it does not affect AMD or Intel collection.
"""

from __future__ import annotations

from typing import Optional

from ..discovery import GpuDevice
from ..fdinfo import DeviceFdinfoSummary
from .base import GpuProvider, empty_gpu_snapshot


class NvidiaProvider(GpuProvider):
    """Skeleton of the future NVIDIA NVML provider."""

    SUPPORTED = False

    def __init__(self, device: GpuDevice):
        super().__init__(device)

    def collect(
        self,
        fdinfo: Optional[DeviceFdinfoSummary],
        now: float,
        max_procs: int,
    ) -> dict:
        del fdinfo, now, max_procs
        return empty_gpu_snapshot(self.device, backend="nvml-pending", power_state="unsupported")
