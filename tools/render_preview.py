#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Render the widget's panel and popup views to PNG without plasmashell.

    python3 tools/render_preview.py SNAPSHOT.json OUTDIR [--scheme dark] [--scale 2]

SNAPSHOT.json is a schema v2 snapshot, e.g. from
``package/contents/scripts/gpu-topd.py --once``. Needs PySide6 and the Kirigami
and Plasma QML modules of an installed Plasma 6 desktop.

Exit status: 0 on success, 1 if QML fails to load or an image cannot be saved,
2 if the widget's QML emitted warnings.

main.qml and the configuration page are not covered: they need plasmashell.
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
UI_MARKERS = ("/package/contents/ui/", "/tools/Preview")
SCHEMES = {
    "light": ("BreezeLight.colors", "breeze"),
    "dark": ("BreezeDark.colors", "breeze-dark"),
}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("outdir", type=Path)
    parser.add_argument("--scheme", choices=sorted(SCHEMES), default="light")
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--gpu", type=int, default=0, help="index of the selected GPU")
    parser.add_argument("--memory-unit", choices=("percent", "absolute"), default="percent")
    parser.add_argument("--no-pipeline", action="store_true")
    parser.add_argument("--vertical-thickness", type=int, default=44)
    return parser.parse_args()


def render(options, config_home):
    scheme_file, icon_theme = SCHEMES[options.scheme]
    scheme = Path("/usr/share/color-schemes") / scheme_file
    if scheme.is_file():
        colours = scheme.read_text(encoding="utf-8")
        (Path(config_home) / "kdeglobals").write_text(
            f"{colours}\n[Icons]\nTheme={icon_theme}\n", encoding="utf-8"
        )
    else:
        print(f"warning: {scheme} not found, using the default colours", file=sys.stderr)

    # Must be set before Qt is imported. A private config dir keeps the render
    # independent of the desktop's current colour scheme.
    os.environ.update(
        QT_QPA_PLATFORM="offscreen",
        QT_QUICK_BACKEND="software",
        QT_QPA_PLATFORMTHEME="kde",
        QT_QUICK_CONTROLS_STYLE="org.kde.desktop",
        QT_SCALE_FACTOR=str(options.scale),
        XDG_CONFIG_HOME=str(config_home),
    )

    from PySide6.QtCore import QEventLoop, QTimer, QUrl, qInstallMessageHandler
    from PySide6.QtGui import QIcon
    from PySide6.QtQuick import QQuickView
    from PySide6.QtWidgets import QApplication

    ours = []

    def on_message(_kind, context, message):
        origin = f"{context.file or ''} {message}"
        print(message, file=sys.stderr)
        if any(marker in origin for marker in UI_MARKERS):
            ours.append(message)

    qInstallMessageHandler(on_message)

    app = QApplication([sys.argv[0]])
    if scheme.is_file():
        app.setProperty("KDE_COLOR_SCHEME_PATH", str(Path(config_home) / "kdeglobals"))
    QIcon.setThemeName(icon_theme)

    snapshot = options.snapshot.read_text(encoding="utf-8")
    json.loads(snapshot)  # fail early on a broken file
    options.outdir.mkdir(parents=True, exist_ok=True)

    common = {"snapshotJson": snapshot, "gpuIndex": options.gpu}
    popup = dict(common, showPipeline=not options.no_pipeline)
    panel = dict(common, memoryUnit=options.memory_unit)
    shots = [
        ("popup", "PreviewPopup.qml", popup),
        ("popup-min", "PreviewPopup.qml", dict(popup, minimumSize=True)),
        ("panel-horizontal", "PreviewPanel.qml", panel),
        ("panel-vertical", "PreviewPanel.qml",
         dict(panel, vertical=True, thickness=options.vertical_thickness)),
    ]

    for name, source, properties in shots:
        view = QQuickView()
        view.setResizeMode(QQuickView.ResizeMode.SizeViewToRootObject)
        view.setInitialProperties(properties)
        view.setSource(QUrl.fromLocalFile(str(TOOLS / source)))
        if view.status() != QQuickView.Status.Ready:
            for error in view.errors():
                print(error.toString(), file=sys.stderr)
            print(f"error: could not load {source}", file=sys.stderr)
            return 1
        view.show()

        # Let layouts settle and bar animations finish.
        loop = QEventLoop()
        QTimer.singleShot(1200, loop.quit)
        loop.exec()

        target = options.outdir / f"{name}.png"
        if not view.grabWindow().save(str(target)):
            print(f"error: could not save {target}", file=sys.stderr)
            return 1
        print(f"{target}  ({view.width()}x{view.height()})")
        view.close()
        view.deleteLater()

    if ours:
        print(f"error: {len(ours)} QML warning(s) from the widget", file=sys.stderr)
        return 2
    return 0


def main():
    options = parse_args()
    with tempfile.TemporaryDirectory(prefix="render-preview-") as config_home:
        return render(options, config_home)


if __name__ == "__main__":
    sys.exit(main())
