#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$ROOT_DIR"

FAST=false
while [[ $# -gt 0 ]]; do
    case "$1" in
        --fast)
            FAST=true
            ;;
        -h|--help)
            cat <<'EOF'
Usage: ./scripts/verify-all.sh [--fast]

Runs all Multilang verification checks in order:
  1. Headless Python test suite (-W error::DeprecationWarning)
  2. Display-enabled Python test suite (when DISPLAY or WAYLAND_DISPLAY is set)
  3. CLI --self-test and --version
  4. Wayland Fcitx5 C++ build & CTest
  5. Rust unit tests + Windows target compile checks (when targets are installed)
  6. Script syntax checks (bash -n & py_compile)
  7. Full Linux release tarball build + extracted --self-test (skipped with --fast)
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

PY="$ROOT_DIR/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
    PY="$(command -v python3)"
fi

echo "==> [1/7] Running headless Python unit tests..."
env -u DISPLAY -u WAYLAND_DISPLAY "$PY" -W error::DeprecationWarning -m unittest discover -s tests -v

if [[ -n "${DISPLAY:-}" || -n "${WAYLAND_DISPLAY:-}" ]]; then
    echo "==> [2/7] Running live display Python unit tests..."
    "$PY" -W error::DeprecationWarning -m unittest discover -s tests -v
else
    echo "==> [2/7] Skipping live display Python run (no DISPLAY/WAYLAND_DISPLAY)."
fi

echo "==> [3/7] Running --self-test and --version..."
"$PY" main.py --self-test
"$PY" main.py --version

echo "==> [4/7] Building and testing Wayland Fcitx5 C++ module..."
cmake -S wayland/fcitx5 -B build/fcitx5 -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON
cmake --build build/fcitx5 --parallel
ctest --test-dir build/fcitx5 --output-on-failure

echo "==> [5/7] Running Rust tests and Windows target cross-checks..."
cargo test --manifest-path native/Cargo.toml
if command -v rustup >/dev/null 2>&1; then
    INSTALLED_TARGETS="$(rustup target list --installed || true)"
    if grep -qx "x86_64-pc-windows-gnu" <<<"$INSTALLED_TARGETS"; then
        RUSTFLAGS="-D warnings" cargo check --manifest-path native/Cargo.toml --target x86_64-pc-windows-gnu --tests
    fi
    if grep -qx "x86_64-pc-windows-msvc" <<<"$INSTALLED_TARGETS"; then
        cargo check --manifest-path native/Cargo.toml --target x86_64-pc-windows-msvc --tests
    fi
fi

echo "==> [6/7] Checking shell and Python maintenance scripts..."
bash -n scripts/*.sh
"$PY" -m py_compile scripts/restart-daemon.py

if [[ "$FAST" == true ]]; then
    echo "==> [7/7] Skipping Linux release tarball build (--fast)."
    exit 0
fi

echo "==> [7/7] Building and verifying Linux release tarball..."
./scripts/build-linux-release.sh
TMPDIR_VERIFY="$(mktemp -d)"
trap 'rm -rf "$TMPDIR_VERIFY"' EXIT
tar -xzf dist/Multilang-Linux-x64.tar.gz -C "$TMPDIR_VERIFY"
"$PY" "$TMPDIR_VERIFY/Multilang-Linux-x64/main.py" --self-test
"$PY" "$TMPDIR_VERIFY/Multilang-Linux-x64/main.py" --version
echo "All verification checks passed."
