#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
BUILD_DIR="$ROOT_DIR/build/fcitx5"
DEST_SO="/usr/lib/fcitx5/multilang.so"
BUILT_SO="$BUILD_DIR/src/multilang.so"

USE_SUDO=false
while [[ $# -gt 0 ]]; do
    case "$1" in
        --sudo)
            USE_SUDO=true
            ;;
        -h|--help)
            cat <<'EOF'
Usage: ./scripts/install-fcitx5-local.sh [--sudo]

Installs the compiled Fcitx5 multilang.so module into the system directory,
reloads Fcitx5 via KWin Wayland, verifies identical SHA-256 hashes, and checks
the active input method. Uses pkexec by default when a Polkit agent is active.
EOF
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 2
            ;;
    esac
    shift
done

if [[ ! -f "$BUILT_SO" ]]; then
    cmake -S "$ROOT_DIR/wayland/fcitx5" -B "$BUILD_DIR" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON
    cmake --build "$BUILD_DIR" --parallel
fi

if [[ "$USE_SUDO" == false ]] && command -v pkexec >/dev/null 2>&1 && pgrep -u "$USER" -f polkit >/dev/null 2>&1; then
    pkexec cmake --install "$BUILD_DIR"
else
    sudo cmake --install "$BUILD_DIR"
fi

if command -v kwriteconfig6 >/dev/null 2>&1; then
    kwriteconfig6 --file kwinrc --group Wayland --key InputMethod "" --notify || true
    (fcitx5-remote -e || true)
    sleep 1
    LAUNCHER_DESKTOP="/usr/share/applications/fcitx5-wayland-launcher.desktop"
    if [[ ! -f "$LAUNCHER_DESKTOP" && -f /usr/share/applications/org.fcitx.Fcitx5.desktop ]]; then
        LAUNCHER_DESKTOP="/usr/share/applications/org.fcitx.Fcitx5.desktop"
    fi
    kwriteconfig6 --file kwinrc --group Wayland --key InputMethod "$LAUNCHER_DESKTOP" --notify
    sleep 2
fi

sha256sum "$DEST_SO" "$BUILT_SO"
BUILT_HASH="$(sha256sum "$BUILT_SO" | awk '{print $1}')"
DEST_HASH="$(sha256sum "$DEST_SO" | awk '{print $1}')"
if [[ "$BUILT_HASH" != "$DEST_HASH" ]]; then
    echo "ERROR: Installed $DEST_SO hash mismatch ($DEST_HASH != $BUILT_HASH)" >&2
    exit 1
fi

if command -v fcitx5-remote >/dev/null 2>&1; then
    fcitx5-remote -n
fi
