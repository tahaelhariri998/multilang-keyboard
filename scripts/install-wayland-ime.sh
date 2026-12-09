#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"

if command -v pacman >/dev/null 2>&1; then
    sudo pacman -S --needed \
        fcitx5 fcitx5-qt fcitx5-gtk fcitx5-configtool cmake gcc
elif command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update
    sudo apt-get install -y \
        fcitx5 fcitx5-frontend-qt6 fcitx5-frontend-gtk3 fcitx5-config-qt \
        cmake g++ libfcitx5core-dev python3-tk
elif command -v dnf >/dev/null 2>&1; then
    sudo dnf install -y \
        fcitx5 fcitx5-qt fcitx5-gtk fcitx5-configtool cmake gcc-c++ \
        fcitx5-devel python3-tkinter
else
    cat >&2 <<'EOF'
Unsupported package manager for automatic Fcitx5 setup.
Install Fcitx5 development files, CMake, and a C++ compiler with your system
package manager, then rerun this script.
EOF
    exit 2
fi

cmake -S "$ROOT_DIR/wayland/fcitx5" \
    -B "$ROOT_DIR/build/fcitx5" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX=/usr \
    -DBUILD_TESTING=ON
cmake --build "$ROOT_DIR/build/fcitx5" --parallel
ctest --test-dir "$ROOT_DIR/build/fcitx5" --output-on-failure
sudo rm -f /usr/share/fcitx5/addon/multilang-addon.conf /usr/share/fcitx5/inputmethod/multilang.conf
sudo cmake --install "$ROOT_DIR/build/fcitx5"

LAUNCHER_DESKTOP="/usr/share/applications/fcitx5-wayland-launcher.desktop"
for candidate in \
    /usr/share/applications/fcitx5-wayland-launcher.desktop \
    /usr/share/applications/org.fcitx.Fcitx5.desktop; do
    if [[ -f "$candidate" ]]; then
        LAUNCHER_DESKTOP="$candidate"
        break
    fi
done

CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
XDG_DESKTOP="${XDG_CURRENT_DESKTOP:-}"
if [[ "${XDG_DESKTOP,,}" == *kde* ]] && command -v kwriteconfig6 >/dev/null 2>&1; then
    kwriteconfig6 --file kwinrc \
        --group Wayland --key InputMethod \
        "$LAUNCHER_DESKTOP" --notify

    # Unbind KDE's Alt+Shift layout shortcut so Fcitx5 handles it without conflict.
    kwriteconfig6 --file kglobalshortcutsrc \
        --group "KDE Keyboard Layout Switcher" \
        --key "Switch to Next Keyboard Layout" \
        "none,Meta+Alt+K,Switch to Next Keyboard Layout"
    if command -v gdbus >/dev/null 2>&1; then
        gdbus call --session --dest org.kde.kglobalaccel \
            --object-path /kglobalaccel \
            --method org.kde.KGlobalAccel.setForeignShortcutKeys \
            "['KDE Keyboard Layout Switcher', 'Switch to Next Keyboard Layout', 'Keyboard Layout Switcher', 'Switch to Next Keyboard Layout']" \
            "@a(ai) []" >/dev/null 2>&1 || true
    fi

    if command -v kreadconfig6 >/dev/null 2>&1; then
        LAYOUTS="$(kreadconfig6 --file "$CONFIG_HOME/kxkbrc" \
            --group Layout --key LayoutList --default us)"
        LAYOUTS="$(python3 -c '
import sys
items = [x.strip() for x in sys.argv[1].split(",") if x.strip()]
rest = [x for x in items if x not in ("us", "ara")]
print(",".join(["us", "ara", *rest]))
' "$LAYOUTS")"
        kwriteconfig6 --file "$CONFIG_HOME/kxkbrc" \
            --group Layout --key Use true
        kwriteconfig6 --file "$CONFIG_HOME/kxkbrc" \
            --group Layout --key LayoutList "$LAYOUTS"

        # Strip XKB group toggles so KWin and Fcitx5 never double-switch.
        OPTIONS="$(kreadconfig6 --file "$CONFIG_HOME/kxkbrc" \
            --group Layout --key Options --default '')"
        NEW_OPTIONS="$(python3 -c '
import sys
opts = [o for o in sys.argv[1].split(",") if o and not o.startswith("grp:")]
print(",".join(opts))
' "$OPTIONS")"
        kwriteconfig6 --file "$CONFIG_HOME/kxkbrc" \
            --group Layout --key Options "$NEW_OPTIONS"
        kwriteconfig6 --file "$CONFIG_HOME/kxkbrc" \
            --group Layout --key LayoutList "$LAYOUTS" --notify
    fi

    if command -v dbus-send >/dev/null 2>&1; then
        dbus-send --session --type=signal /kxkbrc org.kde.keyboard.reloadConfig >/dev/null 2>&1 || true
    fi
    if command -v gdbus >/dev/null 2>&1; then
        US_IDX="$(gdbus call --session --dest org.kde.keyboard \
            --object-path /Layouts --method org.kde.KeyboardLayouts.getLayoutsList 2>/dev/null | \
            python3 -c '
import ast, sys
try:
    groups = ast.literal_eval(sys.stdin.read().strip())[0]
    for i, item in enumerate(groups):
        if item and item[0].split("(", 1)[0] in ("us", "gb", "uk", "en"):
            print(i)
            break
except Exception:
    pass
' || true)"
        if [[ -n "$US_IDX" ]]; then
            gdbus call --session --dest org.kde.keyboard \
                --object-path /Layouts \
                --method org.kde.KeyboardLayouts.setLayout "$US_IDX" >/dev/null 2>&1 || true
        fi
    fi

    WAYLAND_CONFIG="$CONFIG_HOME/fcitx5/conf/wayland.conf"
    mkdir -p "$(dirname -- "$WAYLAND_CONFIG")"
    cat > "$WAYLAND_CONFIG" <<'EOF'
Allow Overriding System XKB Settings=False
EOF
fi

ensure_flag_line() {
    local file="$1"
    local flag="$2"
    mkdir -p "$(dirname -- "$file")"
    touch "$file"
    if ! grep -Fxq "$flag" "$file" 2>/dev/null; then
        printf '%s\n' "$flag" >> "$file"
    fi
}

if [[ "${XDG_SESSION_TYPE:-}" == "wayland" ]]; then
    ENV_DIR="$CONFIG_HOME/environment.d"
    mkdir -p "$ENV_DIR"
    cat > "$ENV_DIR/multilang-fcitx5.conf" <<'EOF'
XMODIFIERS=@im=fcitx
EOF
    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user set-environment XMODIFIERS=@im=fcitx >/dev/null 2>&1 || true
    fi

    for pair in \
        "google-chrome-stable:$CONFIG_HOME/chrome-flags.conf" \
        "google-chrome:$CONFIG_HOME/chrome-flags.conf" \
        "chromium:$CONFIG_HOME/chromium-flags.conf" \
        "opencode-desktop:$CONFIG_HOME/opencode-desktop-flags.conf" \
        "code:$CONFIG_HOME/code-flags.conf"; do
        cmd="${pair%%:*}"
        flag_file="${pair#*:}"
        if command -v "$cmd" >/dev/null 2>&1; then
            ensure_flag_line "$flag_file" "--enable-wayland-ime"
            ensure_flag_line "$flag_file" "--wayland-text-input-version=3"
        fi
    done
    ensure_flag_line "$CONFIG_HOME/electron-flags.conf" "--enable-wayland-ime"
    ensure_flag_line "$CONFIG_HOME/electron-flags.conf" "--wayland-text-input-version=3"
fi

if [[ "${XDG_DESKTOP,,}" == *kde* ]] && [[ "${XDG_SESSION_TYPE:-}" == "wayland" ]] && \
    command -v kwriteconfig6 >/dev/null 2>&1; then
    # Stop Fcitx5 before writing profile/config so it cannot overwrite our edits on exit.
    kwriteconfig6 --file kwinrc --group Wayland --key InputMethod "" --notify
fi
if command -v fcitx5-remote >/dev/null 2>&1 && fcitx5-remote --check >/dev/null 2>&1; then
    fcitx5-remote -e >/dev/null 2>&1 || true
    sleep 1
fi

mkdir -p "$CONFIG_HOME/fcitx5"
FCITX_CONFIG="$CONFIG_HOME/fcitx5/config"
if [[ -e "$FCITX_CONFIG" ]]; then
    cp "$FCITX_CONFIG" "${FCITX_CONFIG}.bak"
fi
cat > "$FCITX_CONFIG" <<'EOF'
[Hotkey]
EnumerateWithTriggerKeys=True
ModifierOnlyKeyTimeout=-1

[Hotkey/TriggerKeys]
0=Alt+Shift_L
1=Alt+Shift_R
2=Shift+Alt_L
3=Shift+Alt_R
4=Shift+Meta_L
5=Shift+Meta_R
6=Control+space
7=Super+space

[Hotkey/AltTriggerKeys]

[Hotkey/EnumerateForwardKeys]

[Hotkey/EnumerateBackwardKeys]

[Hotkey/EnumerateGroupForwardKeys]

[Hotkey/EnumerateGroupBackwardKeys]

[Behavior]
ActiveByDefault=False
ShareInputState=All
ShowInputMethodInformation=True
ShowFirstInputMethodInformation=True
EOF
chmod 600 "$FCITX_CONFIG"

PROFILE="$CONFIG_HOME/fcitx5/profile"
if [[ -e "$PROFILE" ]]; then
    cp "$PROFILE" "${PROFILE}.bak"
fi
cat > "$PROFILE" <<'EOF'
[Groups/0]
Name=Default
Default Layout=us
DefaultIM=keyboard-ara

[Groups/0/Items/0]
Name=keyboard-us
Layout=

[Groups/0/Items/1]
Name=keyboard-ara
Layout=

[GroupOrder]
0=Default
EOF
chmod 600 "$PROFILE"

if [[ "${XDG_DESKTOP,,}" == *kde* ]] && [[ "${XDG_SESSION_TYPE:-}" == "wayland" ]] && \
    command -v kwriteconfig6 >/dev/null 2>&1; then
    kwriteconfig6 --file kwinrc --group Wayland --key InputMethod \
        "$LAUNCHER_DESKTOP" --notify
    sleep 1.5
elif command -v fcitx5 >/dev/null 2>&1; then
    fcitx5 -d >/dev/null 2>&1 || true
    sleep 1.5
fi

cat <<'EOF'

Multilang's Fcitx5 module is installed. Your input profile now has only two
layouts: English (US) and Arabic, with Alt+Shift / Ctrl+Space / Super+Space
switching cleanly between them. Multilang runs silently in the background as a
Fcitx5 module without adding a third input method.

EOF
