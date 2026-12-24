#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
#
# Install the Radeontop GPU Monitor into the current user's Plasma directory (no root needed).
#   ./install.sh            install or upgrade
#   ./install.sh --restart  also restart plasmashell afterwards
#   ./install.sh --symlink  install as a symlink so code edits apply directly (development)

set -euo pipefail

PLUGIN_ID="org.hao.gputop.radeontop"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKG_DIR="$SRC_DIR/package"
TARGET_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/plasma/plasmoids"
TARGET_DIR="$TARGET_ROOT/$PLUGIN_ID"
RESTART=0
SYMLINK=0

for arg in "$@"; do
    case "$arg" in
        --restart) RESTART=1 ;;
        --symlink) SYMLINK=1 ;;
        -h|--help)
            sed -n '5,8p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *)
            echo "Unknown argument: $arg" >&2
            exit 2
            ;;
    esac
done

if [[ ! -f "$PKG_DIR/metadata.json" ]]; then
    echo "$PKG_DIR/metadata.json not found; run this from the repository." >&2
    exit 1
fi

if ! command -v plasmashell >/dev/null 2>&1; then
    echo "Warning: plasmashell not found; is this a KDE Plasma 6 system?" >&2
fi

if ! command -v radeontop >/dev/null 2>&1; then
    echo "Warning: radeontop not found; install it to get the per-block AMD readings." >&2
fi

mkdir -p "$TARGET_ROOT"

if [[ $SYMLINK -eq 1 ]]; then
    rm -rf "$TARGET_DIR"
    ln -s "$PKG_DIR" "$TARGET_DIR"
    echo "Installed as a symlink: $TARGET_DIR -> $PKG_DIR"
else
    # Never let an upgrade write through an earlier --symlink install into the repository
    if [[ -L "$TARGET_DIR" ]]; then
        rm "$TARGET_DIR"
    fi
    if command -v kpackagetool6 >/dev/null 2>&1; then
        if kpackagetool6 --type Plasma/Applet --upgrade "$PKG_DIR" >/dev/null 2>&1; then
            echo "Upgraded with kpackagetool6: $PLUGIN_ID"
        elif kpackagetool6 --type Plasma/Applet --install "$PKG_DIR" >/dev/null 2>&1; then
            echo "Installed with kpackagetool6: $PLUGIN_ID"
        else
            echo "kpackagetool6 failed, copying the files instead." >&2
            rm -rf "$TARGET_DIR"
            cp -r "$PKG_DIR" "$TARGET_DIR"
            echo "Copied to: $TARGET_DIR"
        fi
    else
        rm -rf "$TARGET_DIR"
        cp -r "$PKG_DIR" "$TARGET_DIR"
        echo "Copied to: $TARGET_DIR"
    fi
fi

chmod +x "$TARGET_DIR/contents/scripts/gpu-topd.py" 2>/dev/null || true

# Stop the old daemon so that the new version takes over
"$TARGET_DIR/contents/scripts/gpu-topd.py" --stop >/dev/null 2>&1 || true

cat <<EOF

Installed. Next:
  1. Right-click the panel -> enter edit mode -> Add Widgets
  2. Search for "Radeontop GPU Monitor" and drag it onto the panel

The data daemon is started by the widget; its log is ~/.cache/kde-radeontop/daemon.log
Troubleshooting: $TARGET_DIR/contents/scripts/gpu-topd.py --status
EOF

if [[ $RESTART -eq 1 ]]; then
    echo
    echo "Restarting plasmashell..."
    systemctl --user restart plasma-plasmashell.service
fi
