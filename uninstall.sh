#!/usr/bin/env bash
# Removes SwitchBot Desktop. Add --purge to delete your settings too.
set -euo pipefail

main() {
    local dir="${SWITCHBOT_INSTALL_DIR:-$HOME/.local/share/switchbot-desktop}"
    local config="${XDG_CONFIG_HOME:-$HOME/.config}"

    pkill -f "$dir/app.py" 2>/dev/null || true
    rm -f "$HOME/.local/bin/switchbot-desktop" \
          "$HOME/.local/share/applications/switchbot-desktop.desktop" \
          "$config/autostart/switchbot-desktop.desktop"
    # only delete a folder that really is an install of this app
    if [ -f "$dir/app.py" ] && [ -f "$dir/bot_ble.py" ]; then
        rm -rf "$dir"
    fi
    if [ "${1:-}" = "--purge" ]; then
        rm -rf "$config/switchbot-desktop"
    fi
    echo "SwitchBot Desktop removed."
}

main "$@"
