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

A KDE Plasma 6 panel widget (Plasmoid) that previews the selected GPU's load and VRAM (or shared memory on iGPUs) right in the panel, and opens a popup to preview all GPUs and switch between them for detailed sensors and per-process usage. Every color follows the system light/dark theme.

Inspired by [kde-perfmon](https://github.com/haoyn231/kde-perfmon) (`CompactRepresentation` and process-list interaction) and [DankMaterialShell (DMS)](https://github.com/AvengeMedia/DankMaterialShell) (scroll-to-freeze list refresh). Built entirely with plain QML and a zero-dependency Python standard-library daemon — no C++ plugin compilation needed.

- **Zero external CLI dependencies, zero subprocess forks**: reads Linux kernel `sysfs`, `hwmon`, `intel-rapl`, and `/proc/<pid>/fdinfo` directly — no `amdgpu_top` required and no root permissions needed for `intel_gpu_top`.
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
- In-place reconciled process list (no flicker) that freezes while scrolled down (`Paused · back to top`), expanding rows for full command line, `PPID`, GTT, and media engine usage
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

## Usage

- The panel shows the active GPU's load and VRAM / shared memory usage; click GPU load to open sorted by GPU usage, click VRAM/MEM to open sorted by memory, click again to close.
- Move the widget freely in panel edit mode (`TapHandler` never swallows drag gestures).
- Multi-GPU switching: when 2+ GPUs are detected, click any card pill at the top of the popup to switch both the popup and the panel immediately (persisted by stable PCI address).
- Process list:
  - Click `VRAM` (`Memory` on iGPUs) or `GPU` to sort; click the active chip again to flip direction.
  - Refreshes live at the top; scrolling down freezes the table (`Paused · back to top`) while summary and sensors keep updating.
  - Click any row to expand its full command line, `PPID`, GTT, media engine usage, and memory share.
- Right-click the widget → Configure to adjust refresh interval, memory unit (percent / absolute), max processes, default sort, and visible panel metrics.

## Data Semantics & Collection Cost

- **Single process, zero forks**: `gpu-topd.py` uses only the Python standard library and atomically writes all GPUs to `$XDG_RUNTIME_DIR/kde-gpu-top/snapshot.json` (Schema v2) once per interval.
- **Minimal CPU cost**: `/proc/<pid>/fd` is filtered via `readlink` to `/dev/dri/*` only and cached across frames, deduplicated by `(pid, drm-pdev, drm-client-id)`. Measured dual-GPU sampling (AMD RX 9070 + Intel Arrow Lake-S) takes **~5–6 ms/frame** (< 0.6% of one core).
- **Zero-wake protection**: checks `device/power/runtime_status` first and skips `hwmon`/`pp_dpm` reads whenever a discrete GPU is `suspended`.
- **Automatic cleanup**: exits cleanly when `plasmashell` stops, when no heartbeat arrives for 90 seconds, or on `SIGTERM`.

## Theming & Screenshots

No colors are hardcoded: all text, surfaces, borders, and accents bind to `Kirigami.Theme` and react to light/dark switches instantly.

The hero image `docs/images/screenshot.png` is a 2× light-theme offscreen render (`QT_SCALE_FACTOR=2`) composited onto a blurred wallpaper backdrop with rounded corners and drop shadow. Running `./tools/render-preview.sh` renders 1× raw images in the current scheme and overwrites `docs/images/`.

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

Layout:

```text
package/
  metadata.json               Plasma widget metadata (org.hao.gputop)
  contents/config/            main.xml and config dialog entry
  contents/scripts/
    gpu-topd.py               Multi-GPU collector daemon
    gputop/                   discovery / fdinfo / sysfs_utils / providers (amd, intel, nvidia)
  contents/ui/                main / panel / popup / process list / charts …
tests/test_backend.py         Multi-vendor backend unit tests
tools/                        Offscreen renderers and release packaging script
docs/releases/                Per-version release notes and template
install.sh / uninstall.sh     Source install and uninstall
```

## Troubleshooting

- **Numbers never update**: check `~/.local/share/plasma/plasmoids/org.hao.gputop/contents/scripts/gpu-topd.py --status`; logs live in `~/.cache/kde-gpu-top/daemon.log`.
- **Intel iGPU power is blank**: some distros restrict `/sys/class/powercap/intel-rapl:0:1/energy_uj` to root; load, shared memory, clocks, and process list still work normally.
- **Secondary GPU shows "Suspended"**: D3 zero-wake protection is active; live sensors resume automatically once a workload uses that GPU.
- **Panel item clipped**: disable "Show GPU / VRAM labels" or hide unused metrics in the widget settings.

## License

MIT, see [LICENSE](LICENSE).
