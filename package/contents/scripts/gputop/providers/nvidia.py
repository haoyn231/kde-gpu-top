# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
"""NVIDIA GPU 零负担采集器（二期预留：通过 ctypes 直接调用 libnvidia-ml.so.1）。

设计约定（二期实现）：
1. 进程内通过 ctypes 加载驱动自带的 libnvidia-ml.so.1（NVML），绝不 fork nvidia-smi。
2. 每次采集前同样检查 device/power/runtime_status，处于 suspended 时绝不调用 NVML API，
   防止唤醒笔记本 Optimus / Prime 休眠独显。
3. 本期仅保留架构骨架，未启用时不干扰 AMD 与 Intel 的正常采集。
"""

from __future__ import annotations

from typing import Optional

from ..discovery import GpuDevice
from ..fdinfo import DeviceFdinfoSummary
from .base import GpuProvider, empty_gpu_snapshot


class NvidiaProvider(GpuProvider):
    """二期预留的 NVIDIA NVML Provider 骨架。"""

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
