#!/usr/bin/env bash
set -euo pipefail

BIN_PATH="$HOME/.local/bin/gpu-control-center"
SHARE_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/gpu-control-center"
DESKTOP_PATH="${XDG_DATA_HOME:-$HOME/.local/share}/applications/gpu-control-center.desktop"
ICON_PATH="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/gpu-control-center.svg"

rm -f "$BIN_PATH" "$DESKTOP_PATH" "$ICON_PATH"
rm -rf "$SHARE_DIR"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${XDG_DATA_HOME:-$HOME/.local/share}/applications" >/dev/null 2>&1 || true
fi

echo "Uninstalled GPU Control Center."
echo "Note: ~/.config/uwsm/env-hyprland and backups in ~/.config/uwsm/backups/ were preserved."
