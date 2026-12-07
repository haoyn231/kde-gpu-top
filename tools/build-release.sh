#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
#
# 本地构建 Release 产物：运行单测与 qmllint 后，打包 dist/kde-gpu-top-vX.Y.Z.tar.gz 与 .sha256。

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PKG_DIR="$ROOT/package"
DIST_DIR="$ROOT/dist"
PLUGIN_ID="org.hao.gputop"

cd "$ROOT"

VERSION="$(python3 -c 'import json; print(json.load(open("package/metadata.json"))["KPlugin"]["Version"])')"
ARCHIVE="kde-gpu-top-v${VERSION}.tar.gz"

echo "1/4 运行后端单元测试…"
python3 tests/test_backend.py

if command -v /usr/lib/qt6/bin/qmllint >/dev/null 2>&1; then
    echo "2/4 运行 qmllint…"
    /usr/lib/qt6/bin/qmllint -I /usr/lib/qt6/qml package/contents/ui/*.qml package/contents/ui/config/*.qml || true
else
    echo "2/4 未找到 qmllint，跳过 QML 静态检查。"
fi

echo "3/4 组装打包目录…"
rm -rf "$DIST_DIR"
mkdir -p "$DIST_DIR/$PLUGIN_ID"
cp -a "$PKG_DIR"/. "$DIST_DIR/$PLUGIN_ID/"
find "$DIST_DIR/$PLUGIN_ID" -name "__pycache__" -type d -exec rm -rf {} +
find "$DIST_DIR/$PLUGIN_ID" -name "*.pyc" -delete
chmod +x "$DIST_DIR/$PLUGIN_ID/contents/scripts/gpu-topd.py"

echo "4/4 生成压缩包与 SHA-256 校验文件…"
(
    cd "$DIST_DIR"
    tar -czf "$ARCHIVE" "$PLUGIN_ID"
    sha256sum "$ARCHIVE" > "${ARCHIVE}.sha256"
)

echo "构建完成："
ls -lh "$DIST_DIR/$ARCHIVE" "$DIST_DIR/${ARCHIVE}.sha256"
