<div align="center">
  <h1 align="center">kde-gpu-top</h1>
  <p align="center">Zero-overhead multi-GPU KDE Plasma 6 panel monitor for AMD / Intel (NVIDIA planned), with panel sync &amp; popup switcher</p>
  <p align="center">English | <a href="README.md">中文</a></p>

  <a href="https://github.com/haoyn231/kde-gpu-top/releases/latest"><img src="https://img.shields.io/github/v/release/haoyn231/kde-gpu-top?display_name=tag&label=Version&color=blue" alt="Version"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-green" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Plasma-6-1D99F3" alt="KDE Plasma 6">
  <img src="https://img.shields.io/badge/Qt-6.5%2B-41CD52" alt="Qt 6.5+">
  <img src="https://img.shields.io/badge/Python-3-3776AB" alt="Python 3">
  <img src="https://img.shields.io/badge/Linux-x86__64-informational" alt="Linux x86_64">
  <br>
  <a href="https://github.com/haoyn231/kde-gpu-top/stargazers"><img src="https://img.shields.io/github/stars/haoyn231/kde-gpu-top.svg" alt="GitHub stars"></a>
</div>

---

<p align="center">
  <img width="70%" src="./docs/images/screenshot.png" alt="kde-gpu-top popup: multi-GPU switcher, load ring, VRAM/shared memory, history, adaptive sensors and processes">
</p>

<p align="center"><sub>Multi-GPU switcher, load ring, VRAM / shared-memory bar, 60-second history, adaptive sensors and per-process table</sub></p>

A KDE Plasma 6 panel widget (Plasmoid) that previews the selected GPU's load and VRAM (or shared memory on iGPUs) right in the panel, and opens a popup to preview all GPUs and switch between them for detailed sensors and per-process usage.

- **Zero external CLI dependencies, zero subprocess forks**: pure Python standard library reading kernel `sysfs`, `hwmon`, `intel-rapl`, and `/proc/<pid>/fdinfo` directly — no `amdgpu_top` required and no root permissions needed for `intel_gpu_top`.
- **D3 runtime-suspend zero-wake protection**: checks `power/runtime_status` before reading hardware sensors so sleeping discrete GPUs stay asleep.
- **Multi-GPU preview & panel sync**: a single daemon samples all GPUs and keeps an independent 60-frame history for each card; clicking a card in the popup switches both the popup and the panel immediately, persisted by stable PCI address.

## Supported Vendors

| Vendor | Backend | Privileges | Metrics | Status |
| --- | --- | --- | --- | --- |
| **AMD** (`amdgpu`) | Kernel `sysfs` + `hwmon` + `DRM fdinfo` | Unprivileged user | GFX/Memory/Media load, VRAM/GTT, edge/junction/mem temp, PPT power, fan, SCLK/MCLK/FCLK, voltage, PCIe link, per-process list | **Supported** |
| **Intel** (`i915` / `xe`) | Kernel `sysfs` + `DRM fdinfo` + `hwmon`/`RAPL` | Unprivileged user | Engine/RC6 load, shared memory / local VRAM, GT clocks, power (RAPL uncore / hwmon), temp/fan (Arc dGPU), per-process list | **Supported** |
| **NVIDIA** | In-process `ctypes` via `libnvidia-ml.so.1` (NVML) | Unprivileged user | Provider skeleton reserved (`providers/nvidia.py`), planned for phase 2 | **Planned (Phase 2)** |

## Features

- Panel shows "icon + GPU load + VRAM / shared memory" (percentage or absolute size); load turns amber at ≥70% and red at ≥90%; suspended cards show `Zzz`
- Click GPU load to open the process list sorted by GPU usage; click VRAM/MEM to open sorted by memory; click again to close
- Hover tooltip shows the active GPU details plus a one-line summary of any other GPUs
- When 2 or more GPUs are present, a compact pill switcher appears at the top of the popup with each card's short name and live load
- Adaptive sensor grid tailored to each GPU's capabilities (8 tiles on AMD dGPUs, clean 4-tile single row on Intel iGPUs with automatic "Shared Memory" labels)
- In-place reconciled process list that freezes while scrolled down (`Paused · back to top`), expanding rows for full command line, `PPID`, GTT, and media engine usage
- Bound to `Kirigami.Theme` for instant light/dark and accent-color updates

## Installation (KDE Plasma 6)

### Option 1: Install from Release (recommended)

The release archive is **plain QML plus Python** — no compilation and no external CLI tools required.

1. Requirements: KDE Plasma 6 (Qt 6.5+), `python3` (standard library only).
2. Download `kde-gpu-top-vX.Y.Z.tar.gz` and the matching `.sha256` file from [Releases](https://github.com/haoyn231/kde-gpu-top/releases), then verify:
   ```bash
   sha256sum -c kde-gpu-top-v0.2.0.tar.gz.sha256
   ```
3. Extract into your user Plasma widget directory:
   ```bash
   mkdir -p ~/.local/share/plasma/plasmoids
   tar -xzf kde-gpu-top-v0.2.0.tar.gz -C ~/.local/share/plasma/plasmoids
   chmod +x ~/.local/share/plasma/plasmoids/org.hao.gputop/contents/scripts/gpu-topd.py
   ```
4. Reload Plasma:
   ```bash
   systemctl --user restart plasma-plasmashell.service
   ```
5. Right-click the panel → **Enter Edit Mode** (or **Add Widgets**) → search for **GPU Monitor** / **GPU 监视器** → drag it onto the panel.

> **Migrating from `kde-amdgpu-top` (`org.hao.amdgputop`)**: v0.2.0 renames the plasmoid ID to `org.hao.gputop`. Remove the old "AMD GPU Monitor" from your panel and delete `~/.local/share/plasma/plasmoids/org.hao.amdgputop` (or run `./install.sh` from source) before adding the new **GPU Monitor**.

### Option 2: Install from Source

```bash
git clone https://github.com/haoyn231/kde-gpu-top.git
cd kde-gpu-top
./install.sh --restart
```

For development (symlink install):

```bash
./install.sh --symlink --restart
```

Uninstall:

```bash
./uninstall.sh
```

## Development and Testing

```bash
# Unit tests (mocked sysfs/fdinfo, no GPU required)
python3 tests/test_backend.py

# Live single-frame probe
python3 package/contents/scripts/gpu-topd.py --once

# QML static checks
/usr/lib/qt6/bin/qmllint -I /usr/lib/qt6/qml package/contents/ui/*.qml package/contents/ui/config/*.qml

# Offscreen render popup, panel and error state into docs/images/
./tools/render-preview.sh

# Build release archive & sha256 into dist/
./tools/build-release.sh
```

## License

MIT, see [LICENSE](LICENSE).
