# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
"""各厂商零负担 GPU 采集器包。"""

from .amd import AmdProvider
from .base import GpuProvider, empty_gpu_snapshot
from .intel import IntelProvider
from .nvidia import NvidiaProvider

__all__ = [
    "AmdProvider",
    "GpuProvider",
    "IntelProvider",
    "NvidiaProvider",
    "empty_gpu_snapshot",
]
