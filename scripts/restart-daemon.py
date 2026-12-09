#!/usr/bin/env python3
"""Safely restart or verify the local Multilang background daemon and Wayland IPC."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_LOG = ROOT_DIR / "scratch-daemon.log"


def find_multilang_pids() -> list[tuple[int, list[str]]]:
    """Return active PIDs running Multilang main.py by inspecting /proc cmdline."""
    pids: list[tuple[int, list[str]]] = []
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
            pids.append((pid, args))
    return pids


def socket_path() -> Path:
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir and os.path.isabs(runtime_dir):
        base = Path(runtime_dir) / "multilang"
    else:
        base = Path(f"/tmp/multilang-{os.getuid()}")
    return base / "correction.sock"


def query_ipc(sock: Path, message: str, timeout: float = 2.0) -> str:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(timeout)
        client.connect(str(sock))
        client.sendall((message + "\n").encode("utf-8"))
        return client.recv(4096).decode("utf-8", errors="replace").rstrip("\r\n")


def stop_existing_daemons() -> None:
    existing = find_multilang_pids()
    print(f"Existing main.py PIDs: {existing}")
    for pid, _ in existing:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass

    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline and find_multilang_pids():
        time.sleep(0.1)

    remaining = find_multilang_pids()
    if remaining:
        for pid, _ in remaining:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        time.sleep(0.2)


def spawn_daemon(debug: bool, log_path: Path) -> int:
    py = ROOT_DIR / ".venv" / "bin" / "python"
    python_bin = str(py) if py.is_file() else sys.executable
    cmd = [python_bin, str(ROOT_DIR / "main.py"), "--start-in-background"]
    if debug:
        cmd.append("--debug")

    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("ab") as logf:
        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT_DIR),
            stdin=subprocess.DEVNULL,
            stdout=logf,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
    print(f"Spawned main.py PID: {proc.pid}")
    return proc.pid


def wait_for_ready(sock: Path, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if sock.exists():
            try:
                if query_ipc(sock, "PING", timeout=1.0) == "READY":
                    return
            except OSError:
                pass
        time.sleep(0.1)
    raise RuntimeError(f"Timed out waiting for READY on {sock}")


def verify_live_ipc(sock: Path) -> None:
    alive = find_multilang_pids()
    print(f"Alive main.py PIDs: {alive}")
    if len(alive) != 1:
        raise RuntimeError(f"Expected exactly 1 running daemon, found {alive}")

    expected_checks = [
        ("PING", lambda r: r == "READY"),
        ("STATE", lambda r: r.startswith("READY\t")),
        ("WORD\tحقخلقثسسهخى", lambda r: r == "FIX\ten\t1\tprogression"),
        ("WORD\tteh\ten\t ", lambda r: r == "FIX\ten\t0\tthe"),
        ("WORD\tاللوحه\tar\t ", lambda r: r == "FIX\tar\t0\tاللوحة"),
        ("RESET", lambda r: r == "OK"),
    ]
    for query, predicate in expected_checks:
        reply = query_ipc(sock, query)
        print(f"{query!r} -> {reply!r}")
        if not predicate(reply):
            raise AssertionError(f"Unexpected reply for {query!r}: {reply!r}")
    query_ipc(sock, "RESET")


def main() -> int:
    parser = argparse.ArgumentParser(description="Restart and verify the local Multilang daemon")
    parser.add_argument("--debug", action="store_true", help="pass --debug to main.py")
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="verify the active daemon and IPC socket without restarting",
    )
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG, help="log file path when restarting")
    args = parser.parse_args()

    sock = socket_path()
    if not args.check_only:
        stop_existing_daemons()
        spawn_daemon(debug=args.debug, log_path=args.log)
        wait_for_ready(sock, timeout=5.0)
        time.sleep(0.3)

    verify_live_ipc(sock)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
