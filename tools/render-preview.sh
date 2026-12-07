#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
#
# 采集真实多卡数据，把弹窗、面板、错误态离屏渲染成 PNG（输出到 docs/images/）。
# 依赖：qt6-declarative（/usr/lib/qt6/bin/qml）。

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
QML_BIN="${QML_BIN:-/usr/lib/qt6/bin/qml}"
SNAPSHOT=/tmp/gpu-preview.json

cd "$ROOT"

LIVE="${XDG_RUNTIME_DIR:-/tmp}/kde-gpu-top/snapshot.json"
if [[ -f "$LIVE" ]]; then
    cp "$LIVE" "$SNAPSHOT"
    echo "已复制运行中的快照：$LIVE"
else
    "$ROOT/package/contents/scripts/gpu-topd.py" --once > "$SNAPSHOT"
    echo "已采集单帧快照：$SNAPSHOT"
fi

environment=(QML_XHR_ALLOW_FILE_READ=1 QT_QPA_PLATFORMTHEME=KDE QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software)

echo "渲染弹窗（主显卡）…"
rm -f /tmp/gpu-preview-mode.txt
echo 0 > /tmp/gpu-preview-index.txt
env "${environment[@]}" timeout 60 "$QML_BIN" tools/preview.qml 2>&1 | grep -v "legacy metadata\|platform plugin\|installEventFilter" || true
cp /tmp/preview-full.png "$ROOT/docs/images/screenshot.png"

echo "渲染面板…"
env "${environment[@]}" timeout 60 "$QML_BIN" tools/preview-compact.qml 2>&1 | grep -v "legacy metadata\|platform plugin\|installEventFilter" || true
cp /tmp/preview-compact.png "$ROOT/docs/images/panel.png"

echo "渲染错误态…"
echo error > /tmp/gpu-preview-mode.txt
env "${environment[@]}" timeout 60 "$QML_BIN" tools/preview.qml 2>&1 | grep -v "legacy metadata\|platform plugin\|installEventFilter" || true
cp /tmp/preview-full.png "$ROOT/docs/images/popup-error.png"
rm -f /tmp/gpu-preview-mode.txt /tmp/gpu-preview-index.txt

echo "完成：docs/images/screenshot.png、docs/images/panel.png、docs/images/popup-error.png"
