#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
SHARE_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/gpu-control-center"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"

echo "Checking Python GTK4 / libadwaita dependencies..."
python3 - <<'EOF'
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw  # noqa: F401
EOF

mkdir -p "$BIN_DIR" "$SHARE_DIR" "$APPS_DIR" "$ICONS_DIR"

rm -rf "$SHARE_DIR/gpu_control_center"
cp -r "$REPO_DIR/gpu_control_center" "$SHARE_DIR/"
install -m 755 "$REPO_DIR/bin/gpu-control-center" "$BIN_DIR/gpu-control-center"
install -m 644 "$REPO_DIR/assets/gpu-control-center.svg" "$ICONS_DIR/gpu-control-center.svg"

sed "s|^Exec=.*|Exec=$BIN_DIR/gpu-control-center|" \
    "$REPO_DIR/assets/gpu-control-center.desktop" > "$APPS_DIR/gpu-control-center.desktop"
chmod 644 "$APPS_DIR/gpu-control-center.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" >/dev/null 2>&1 || true
fi

echo "Installed GPU Control Center:"
echo "  Binary:  $BIN_DIR/gpu-control-center"
echo "  Package: $SHARE_DIR/gpu_control_center"
echo "  Desktop: $APPS_DIR/gpu-control-center.desktop"
