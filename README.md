# Radeontop GPU Monitor

A KDE Plasma 6 panel widget that shows what `radeontop` shows: GPU load, the
graphics pipeline blocks, VRAM, GTT and the shader and memory clocks. It was made
to watch llama.cpp running on an AMD Radeon 660M integrated GPU.

This is a fork of [haoyn231/kde-gpu-top](https://github.com/haoyn231/kde-gpu-top)
(MIT), a multi-GPU monitor for AMD and Intel. The collector, process list and
overall design come from that project; the fork adds the radeontop readings and
GTT display and translates the interface to English.

![Popup during inference: VRAM and GTT bars, radeontop clocks and pipeline blocks, load history, sensors and processes](docs/images/popup.png)

![Panel view: GPU load, VRAM and GTT](docs/images/panel.png)

<sub>Offscreen renders of the widget with example data.</sub>

## What it shows

**Panel:** GPU load, VRAM (or shared memory) and GTT, as a percentage or as the
used size. Load turns amber at 70% and red at 90%; VRAM and GTT at 75% and 90%.
Clicking GPU load opens the process list sorted by GPU use, clicking VRAM or GTT
opens it sorted by memory. The tooltip adds temperature, power and both clocks.

GTT is system memory used by the GPU. On an integrated GPU, a llama.cpp model
that does not fit in VRAM spills into it, so it is worth watching next to VRAM.

**Popup:**

- VRAM and GTT bars.
- A `radeontop` section (AMD only): shader and memory clock bars, and the pipeline
  blocks Event Engine (`ee`), Vertex Grouper + Tesselator (`vgt`), Texture
  Addresser (`ta`), Shader Export (`sx`), Sequencer Instruction Cache (`sh`),
  Shader Interpolator (`spi`), Scan Converter (`sc`), Primitive Assembly (`pa`),
  Depth Block (`db`) and Color Block (`cb`). Blocks the GPU does not report are
  left out; idle blocks are dimmed.
- GPU load history (the last 60 samples) and the sensors the card provides.
- A process list with per-process GPU, VRAM and GTT use (a single memory column
  on GPUs with shared memory only). Sorting by memory counts VRAM and GTT
  together. Click a row for its command line and total GPU memory. Scrolling down
  freezes the list.
- With more than one GPU, a switcher at the top. The panel follows the selection.

When the popup is too small for everything, the part above the process list
scrolls.

## Requirements

- KDE Plasma 6 with Qt 6.6 or later. Developed against Plasma 6.8.4 and Qt 6.12
  on Fedora.
- Python 3 (standard library only).
- `radeontop` for the pipeline blocks (Fedora: `sudo dnf install radeontop`).
  Without it the rest of the widget still works, from kernel interfaces.

## Install and uninstall

```bash
./install.sh             # install or upgrade for the current user, no root needed
./install.sh --restart   # the same, then restart plasmashell
./install.sh --symlink   # symlink the package, for development
./uninstall.sh
```

Then right-click the panel, choose to add widgets, and drag **Radeontop GPU
Monitor** onto it. The plugin id is `org.hao.gputop.radeontop`, which differs from
upstream's, so both widgets can be installed.

## Configuration

Right-click the widget and open its settings:

| Group | Options |
| --- | --- |
| General | Update interval (1 to 10 s) |
| Panel | GPU icon, GPU load, VRAM / shared memory, GTT, text labels, memory as percentage or used size |
| Popup | Show radeontop pipeline blocks |
| Process list | Maximum rows, default sort column |

GTT is hidden on GPUs that report none, or that have shared memory only.

## How it works

The widget starts `gpu-topd.py`, a Python daemon that samples all GPUs once per
interval and atomically writes `snapshot.json` to `$XDG_RUNTIME_DIR/kde-radeontop/`.
The QML side only reads that file.

- For each AMD GPU the daemon keeps one `radeontop` process running and reads its
  dump output. When radeontop provides them, GPU load and the clocks come from it.
- Memory, temperature, power and voltage are read from sysfs and hwmon; the
  process list comes from DRM fdinfo.
- A runtime-suspended GPU is not read, and its radeontop process is stopped.
- The daemon exits when plasmashell is gone or the widget stops checking in for
  90 seconds.

## Troubleshooting

Start with the daemon's own report:

```bash
~/.local/share/plasma/plasmoids/org.hao.gputop.radeontop/contents/scripts/gpu-topd.py --status
```

The log is `~/.cache/kde-radeontop/daemon.log`.

- **The radeontop section shows a message instead of bars:** the message says why,
  for example that radeontop is not installed. Run `radeontop -d - -l 1` in a
  terminal to check it on its own.
- **No radeontop section:** the selected GPU is not an AMD GPU, or it is asleep.
- **Numbers do not update:** check the status and log above.
- **The panel item is too wide:** turn off the text labels or some metrics.

## Tests

```bash
# Backend unit tests (no GPU needed)
python3 tests/test_backend.py

# One live sample as JSON
package/contents/scripts/gpu-topd.py --once

# Render the panel and popup to PNG without plasmashell
package/contents/scripts/gpu-topd.py --once > snapshot.json
python3 tools/render_preview.py snapshot.json out/ --scheme dark
```

The renderer needs PySide6. It covers the panel and popup views, not `main.qml`
or the settings page, which run inside plasmashell. A real snapshot contains
process names and command lines; check it and the images before sharing them.

## License

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 haoyn231 and contributors.
