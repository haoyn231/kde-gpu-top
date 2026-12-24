#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 haoyn231
# SPDX-License-Identifier: MIT
#
# Build the release archive: run the tests and qmllint, then write
# dist/kde-radeontop-vX.Y.Z.tar.gz and its .sha256.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PKG_DIR="$ROOT/package"
DIST_DIR="$ROOT/dist"
PLUGIN_ID="org.hao.gputop.radeontop"

cd "$ROOT"

VERSION="$(python3 -c 'import json; print(json.load(open("package/metadata.json"))["KPlugin"]["Version"])')"
ARCHIVE="kde-radeontop-v${VERSION}.tar.gz"

echo "1/4 Running backend unit tests..."
python3 tests/test_backend.py

if command -v /usr/lib/qt6/bin/qmllint >/dev/null 2>&1; then
    echo "2/4 Running qmllint..."
    /usr/lib/qt6/bin/qmllint -I /usr/lib/qt6/qml package/contents/ui/*.qml package/contents/ui/config/*.qml || true
else
    echo "2/4 qmllint not found, skipping the QML static check."
fi

echo "3/4 Assembling the package directory..."
rm -rf "$DIST_DIR"
mkdir -p "$DIST_DIR/$PLUGIN_ID"
cp -a "$PKG_DIR"/. "$DIST_DIR/$PLUGIN_ID/"
find "$DIST_DIR/$PLUGIN_ID" -name "__pycache__" -type d -exec rm -rf {} +
find "$DIST_DIR/$PLUGIN_ID" -name "*.pyc" -delete
chmod +x "$DIST_DIR/$PLUGIN_ID/contents/scripts/gpu-topd.py"

echo "4/4 Creating the archive and SHA-256 checksum..."
(
    cd "$DIST_DIR"
    tar -czf "$ARCHIVE" "$PLUGIN_ID"
    sha256sum "$ARCHIVE" > "${ARCHIVE}.sha256"
)

echo "Build finished:"
ls -lh "$DIST_DIR/$ARCHIVE" "$DIST_DIR/${ARCHIVE}.sha256"
