#!/usr/bin/env python3
"""End-to-end live KDE Wayland + Fcitx5 + Multilang IPC diagnostic."""

from __future__ import annotations

import argparse
import ast
import hashlib
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time

ROOT_DIR = Path(__file__).resolve().parent.parent
INSTALLED_SO = Path("/usr/lib/fcitx5/multilang.so")
BUILD_SO_CANDIDATES = (
    ROOT_DIR / "build" / "fcitx5" / "src" / "multilang.so",
    ROOT_DIR / "build" / "fcitx5" / "multilang.so",
)

_GVARIANT_RE = re.compile(
    r"'(?:\\.|[^'\\])*'"
    r'|"(?:\\.|[^"\\])*"'
    r"|@[a-zA-Z0-9(){}_\[\]]+\s*"
    r"|\b(?:u?int(?:16|32|64)|byte|double)\s+(?=[-+]?(?:0x[0-9a-fA-F]+|\d))"
    r"|\b(true|false)\b"
)


def parse_gvariant(text: str):
    def _rep(m: re.Match[str]) -> str:
        tok = m.group(0)
        if tok[0] in ("'", '"'):
            return tok
        b = m.group(1)
        if b is not None:
            return "True" if b == "true" else "False"
        return ""

    return ast.literal_eval(_GVARIANT_RE.sub(_rep, text.strip()))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def socket_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime and os.path.isabs(runtime):
        return Path(runtime) / "multilang" / "correction.sock"
    return Path(f"/tmp/multilang-{os.getuid()}") / "correction.sock"


def find_multilang_pids() -> list[int]:
    pids: list[int] = []
    self_pid = os.getpid()
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        pid = int(entry)
        if pid == self_pid:
            continue
        try:
            raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError:
            continue
        args = [part.decode("utf-8", errors="ignore") for part in raw.split(b"\x00") if part]
        if any(part.endswith("/multilang/main.py") or part == "main.py" for part in args):
            pids.append(pid)
    return pids


def gdbus_fcitx(method: str) -> str | None:
    if not shutil.which("gdbus"):
        return None
    return subprocess.check_output(
        [
            "gdbus",
            "call",
            "--session",
            "--dest",
            "org.fcitx.Fcitx5",
            "--object-path",
            "/controller",
            "--method",
            f"org.fcitx.Fcitx.Controller1.{method}",
        ],
        text=True,
        stderr=subprocess.DEVNULL,
        timeout=3,
    ).strip()


def run_diagnostics(log_file: Path | None) -> int:
    failures: list[str] = []
    warnings: list[str] = []

    print("=== 1. Fcitx5 & Multilang Addon ===")
    if not shutil.which("fcitx5-remote"):
        failures.append("fcitx5-remote not found")
    else:
        chk = subprocess.run(
            ["fcitx5-remote", "--check"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        if chk.returncode != 0:
            failures.append("fcitx5 daemon is not running")
        else:
            active_im = subprocess.check_output(["fcitx5-remote", "-n"], text=True, timeout=2).strip()
            print(f"Fcitx5 running: active IM = {active_im!r}")
            addons_raw = gdbus_fcitx("GetAddons")
            if addons_raw:
                addons = parse_gvariant(addons_raw)[0]
                ml_addons = [a for a in addons if a and a[0] == "multilang"]
                if not ml_addons or not bool(ml_addons[0][5]):
                    failures.append(f"multilang addon not enabled in Fcitx5: {ml_addons!r}")
                else:
                    print(f"Fcitx5 addon enabled: {ml_addons[0]!r}")

    if not INSTALLED_SO.is_file():
        failures.append(f"Missing {INSTALLED_SO}")
    else:
        inst_hash = sha256_file(INSTALLED_SO)
        print(f"Installed {INSTALLED_SO}: sha256={inst_hash[:16]}...")
        built_so = next((p for p in BUILD_SO_CANDIDATES if p.is_file()), None)
        if built_so is not None:
            built_hash = sha256_file(built_so)
            print(f"Built     {built_so}: sha256={built_hash[:16]}...")
            if built_hash != inst_hash:
                failures.append(
                    f"Installed {INSTALLED_SO} differs from built {built_so} (re-run ./scripts/install-fcitx5-local.sh)"
                )

    print("\n=== 2. Multilang Daemon & Persistent IPC Socket ===")
    pids = find_multilang_pids()
    if len(pids) != 1:
        failures.append(f"Expected 1 running main.py daemon, found PIDs {pids}")
    else:
        print(f"Single main.py daemon running: PID {pids[0]}")

    sock = socket_path()
    if not sock.exists():
        failures.append(f"Missing IPC socket {sock}")
    else:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(5.0)
                client.connect(str(sock))
                with client.makefile("rb") as reader:
                    client.sendall(b"PING\n")
                    ping_resp = reader.readline().decode("utf-8", "replace").rstrip("\r\n")
                    if ping_resp != "READY":
                        failures.append(f"PING returned {ping_resp!r}, expected 'READY'")
                    else:
                        print("PING -> READY; sleeping 2.2s on same open socket...")
                    time.sleep(2.2)
                    client.sendall(b"WORD\t\xd8\xa7\xd8\xab\xd9\x85\xd9\x85\xd8\xae\tar\t \n")
                    keep_resp = reader.readline().decode("utf-8", "replace").rstrip("\r\n")
                    if keep_resp != "FIX\ten\t1\thello":
                        failures.append(
                            f"Persistent socket after 2.2s failed: got {keep_resp!r}"
                        )
                    else:
                        print(f"Keepalive after 2.2s -> {keep_resp!r} (OK)")

                    matrix = [
                        ("RESET", "OK"),
                        ("WORD\tsghl\tar\t ", "FIX\tar\t1\tسلام"),
                        ("WORD\tمههمة\tar\t ", "FIX\tar\t0\tمهمة"),
                        ("WORD\tالمكلوب\tar\t ", "FIX\tar\t0\tالمطلوب"),
                        ("WORD\tteh\ten\t ", "FIX\ten\t0\tthe"),
                        ("RESET", "OK"),
                        ("WORD\tهذا\tar\t ", "NONE"),
                        ("WORD\ti,\tar\t ", "FIX\tar\t1\tهو"),
                        ("RESET", "OK"),
                    ]
                    for query, expected in matrix:
                        client.sendall((query + "\n").encode("utf-8"))
                        got = reader.readline().decode("utf-8", "replace").rstrip("\r\n")
                        print(f"  {query!r:28s} -> {got!r}")
                        if got != expected:
                            failures.append(
                                f"IPC matrix mismatch for {query!r}: expected {expected!r}, got {got!r}"
                            )
        except OSError as exc:
            failures.append(f"IPC socket test failed: {exc}")

    print("\n=== 3. KDE Layout Sync & Fcitx5 Connected Apps ===")
    try:
        layouts_raw = subprocess.check_output(
            [
                "gdbus",
                "call",
                "--session",
                "--dest",
                "org.kde.keyboard",
                "--object-path",
                "/Layouts",
                "--method",
                "org.kde.KeyboardLayouts.getLayoutsList",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        cur_raw = subprocess.check_output(
            [
                "gdbus",
                "call",
                "--session",
                "--dest",
                "org.kde.keyboard",
                "--object-path",
                "/Layouts",
                "--method",
                "org.kde.KeyboardLayouts.getLayout",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        layouts = parse_gvariant(layouts_raw)[0]
        idx_m = re.search(r"uint32\s+(\d+)", cur_raw)
        if idx_m and int(idx_m.group(1)) < len(layouts):
            kde_cur = layouts[int(idx_m.group(1))][0]
            print(f"KDE active layout: {kde_cur!r} (list={[x[0] for x in layouts]})")
    except Exception as exc:
        warnings.append(f"Could not query KDE KeyboardLayouts: {exc}")

    debug_raw = gdbus_fcitx("DebugInfo")
    if debug_raw:
        debug_text = parse_gvariant(debug_raw)[0]
        print("Fcitx5 DebugInfo:")
        for line in debug_text.splitlines():
            print(f"  {line}")

    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    env_file = config_home / "environment.d" / "multilang-fcitx5.conf"
    if not env_file.is_file() or "XMODIFIERS=@im=fcitx" not in env_file.read_text(encoding="utf-8", errors="ignore"):
        failures.append(f"Missing XMODIFIERS=@im=fcitx in {env_file}")
    else:
        print(f"Env file OK: {env_file}")

    flag_targets = [("electron-flags.conf", None)]
    if shutil.which("google-chrome-stable") or shutil.which("google-chrome"):
        flag_targets.append(("chrome-flags.conf", "google-chrome"))
    if shutil.which("chromium"):
        flag_targets.append(("chromium-flags.conf", "chromium"))
    if shutil.which("opencode-desktop"):
        flag_targets.append(("opencode-desktop-flags.conf", "opencode-desktop"))

    for flag_name, _cmd in flag_targets:
        fpath = config_home / flag_name
        if not fpath.is_file() or "--enable-wayland-ime" not in fpath.read_text(encoding="utf-8", errors="ignore"):
            failures.append(f"Missing --enable-wayland-ime in {fpath}")
        else:
            print(f"Flag file OK: {fpath}")

    for proc_name, label in (("chrome", "Google Chrome"), ("opencode-desktop", "OpenCode Desktop")):
        pg = subprocess.run(["pgrep", "-f", proc_name], capture_output=True, text=True)
        if pg.returncode == 0:
            missing_flag = False
            for pid_str in pg.stdout.splitlines():
                try:
                    cmd = Path(f"/proc/{pid_str}/cmdline").read_bytes().decode("utf-8", "ignore")
                except OSError:
                    continue
                if "--ozone-platform=wayland" in cmd and "--enable-wayland-ime" not in cmd:
                    missing_flag = True
                    break
            if missing_flag:
                warnings.append(
                    f"{label} is still running from before --enable-wayland-ime was added; restart {label} once to attach it to Fcitx5."
                )

    if log_file and log_file.is_file():
        print(f"\n=== 4. Privacy & IPC Log Check ({log_file}) ===")
        tail_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]
        ipc_lines = [ln for ln in tail_lines if "IPC verb=" in ln]
        for ln in ipc_lines[-10:]:
            print(f"  {ln}")
        for secret in ("المكلوب", "مههمة", "اثممخ"):
            if any(secret in ln for ln in ipc_lines):
                failures.append(f"Privacy leak: typed text appeared in IPC log {log_file}")
                break

    if warnings:
        print("\nWARNINGS:")
        for w in warnings:
            print(f"  - {w}")
    if failures:
        print("\nFAILURES:", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1

    print("\nALL LIVE DIAGNOSTIC CHECKS PASSED.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Live KDE Wayland diagnostic for Multilang")
    parser.add_argument("--log", type=Path, default=None, help="Optional daemon log file to inspect for IPC lines")
    args = parser.parse_args()
    return run_diagnostics(args.log)


if __name__ == "__main__":
    raise SystemExit(main())
