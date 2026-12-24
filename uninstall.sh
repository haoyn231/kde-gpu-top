#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
#
# Uninstall the widget: remove the Plasma package, stop the daemon and delete runtime files.
# The Plasma configuration is left alone (remove any leftover applet from the panel yourself).

set -euo pipefail

PLUGIN_ID="org.hao.gputop.radeontop"
TARGET_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/plasma/plasmoids"
TARGET_DIR="$TARGET_ROOT/$PLUGIN_ID"
SCRIPT="$TARGET_DIR/contents/scripts/gpu-topd.py"

if [[ -x "$SCRIPT" ]]; then
    "$SCRIPT" --stop >/dev/null 2>&1 || true
fi

if command -v kpackagetool6 >/dev/null 2>&1; then
    kpackagetool6 --type Plasma/Applet --remove "$PLUGIN_ID" >/dev/null 2>&1 || true
fi
rm -rf "$TARGET_DIR"

if [[ -n "${XDG_RUNTIME_DIR:-}" ]]; then
    rm -rf "$XDG_RUNTIME_DIR/kde-radeontop"
fi
rm -rf "/tmp/kde-radeontop-$(id -u)"
rm -rf "${XDG_CACHE_HOME:-$HOME/.cache}/kde-radeontop"

echo "Uninstalled $PLUGIN_ID."
echo "If an empty slot remains on the panel, right-click it -> edit mode -> remove."
