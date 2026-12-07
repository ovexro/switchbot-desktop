#!/usr/bin/env bash
# SwitchBot Desktop installer / updater.
#
#   curl -fsSL https://raw.githubusercontent.com/ovexro/switchbot-desktop/main/install.sh | bash
#
# Installs into ~/.local/share/switchbot-desktop with its own virtualenv.
# sudo is used only if system packages are missing. Settings are never touched.
set -euo pipefail

main() {
    local repo="${SWITCHBOT_REPO_URL:-https://github.com/ovexro/switchbot-desktop.git}"
    local dir="${SWITCHBOT_INSTALL_DIR:-$HOME/.local/share/switchbot-desktop}"
    local bin="$HOME/.local/bin" apps="$HOME/.local/share/applications"
    local sudo="sudo"
    [ "$(id -u)" -eq 0 ] && sudo=""

    step() { printf '\n\033[1m%s\033[0m\n' "$1"; }
    die()  { printf '\nError: %s\n' "$1" >&2; exit 1; }

    step "Checking system packages..."
    if command -v apt-get >/dev/null 2>&1; then
        local want=(git python3 python3-venv bluez iputils-ping
                    libgl1 libegl1 libglib2.0-0 libfontconfig1 libdbus-1-3
                    libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-image0
                    libxcb-keysyms1 libxcb-randr0 libxcb-render-util0
                    libxcb-shape0 libxcb-xinerama0 libxcb-xkb1)
        local missing=() p
        for p in "${want[@]}"; do
            # t64: newer Ubuntu/Debian renamed some libraries
            dpkg -s "$p" >/dev/null 2>&1 || dpkg -s "${p}t64" >/dev/null 2>&1 || missing+=("$p")
        done
        if [ "${#missing[@]}" -gt 0 ]; then
            echo "  Installing: ${missing[*]}"
            $sudo apt-get update -qq
            $sudo apt-get install -y --no-install-recommends "${missing[@]}"
        fi
    elif command -v dnf >/dev/null 2>&1; then
        $sudo dnf install -y git python3 bluez iputils
    elif command -v pacman >/dev/null 2>&1; then
        $sudo pacman -S --needed --noconfirm git python bluez iputils
    else
        echo "  Unknown package manager: make sure git, python3 and bluez are installed."
    fi
    command -v git >/dev/null 2>&1 || die "git is missing"
    command -v python3 >/dev/null 2>&1 || die "python3 is missing"

    step "Fetching SwitchBot Desktop..."
    if [ -d "$dir/.git" ]; then
        git -C "$dir" pull --ff-only
    else
        mkdir -p "$(dirname "$dir")"
        git clone --depth 1 "$repo" "$dir"
    fi

    step "Setting up the Python environment..."
    [ -x "$dir/.venv/bin/pip" ] || python3 -m venv "$dir/.venv"
    "$dir/.venv/bin/pip" install --quiet --upgrade pip
    "$dir/.venv/bin/pip" install --quiet -r "$dir/requirements.txt"

    step "Adding the menu entry and the switchbot-desktop command..."
    mkdir -p "$bin" "$apps"
    cat > "$bin/switchbot-desktop" <<EOF
#!/usr/bin/env bash
exec "$dir/.venv/bin/python" "$dir/app.py" "\$@"
EOF
    chmod +x "$bin/switchbot-desktop"
    cat > "$apps/switchbot-desktop.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SwitchBot Desktop
Comment=Control your SwitchBot Bot over Bluetooth
Comment[ro]=Controlează SwitchBot Bot prin Bluetooth
Exec="$dir/.venv/bin/python" "$dir/app.py"
Icon=$dir/icon.svg
Terminal=false
Categories=Utility;
StartupWMClass=switchbot-desktop
EOF
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$apps" >/dev/null 2>&1 || true

    step "Done!"
    echo "  Open 'SwitchBot Desktop' from the menu, or run: $bin/switchbot-desktop"
}

# wrapped in a function so a half-downloaded script does nothing
main "$@"
