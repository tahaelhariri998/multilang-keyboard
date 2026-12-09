"""Private, same-user IPC used by the Fcitx5 Wayland input method and instance control."""

from __future__ import annotations

import errno
import logging
import os
import socket
import socketserver
import stat
import threading
import time
from pathlib import Path

logger = logging.getLogger("multilang.wayland")


def socket_path(name: str = "correction.sock") -> Path:
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir and os.path.isabs(runtime_dir):
        directory = Path(runtime_dir) / "multilang"
    else:
        uid = getattr(os, "getuid", lambda: os.getpid())()
        directory = Path("/tmp") / f"multilang-{uid}"
    return directory / name


def show_running_instance(name: str | None = None) -> bool:
    """Ask an existing Multilang Linux instance to show its window, if one is active."""
    if not hasattr(socket, "AF_UNIX"):
        return False
    names = (name,) if name else ("correction.sock", "instance.sock")
    for sock_name in names:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            client.settimeout(0.5)
            client.connect(str(socket_path(sock_name)))
            client.sendall(b"SHOW\n")
            if client.recv(64) == b"SHOWN\n":
                return True
        except OSError:
            continue
        finally:
            client.close()
    return False


class _RequestHandler(socketserver.StreamRequestHandler):
    idle_timeout = 300.0

    def setup(self):
        self.request.settimeout(self.idle_timeout)
        super().setup()

    def handle(self):
        monitor = self.server.monitor
        try:
            while True:
                try:
                    line = self.rfile.readline(8193)
                except (TimeoutError, OSError):
                    return
                if not line:
                    return
                started_at = time.monotonic()
                if len(line) > 8192 or not line.endswith(b"\n"):
                    self.wfile.write(b"ERR\n")
                    self.wfile.flush()
                    logger.debug("IPC verb=ERR reason=oversize bytes=%d", len(line))
                    return
                try:
                    request = line.decode("utf-8").rstrip("\n")
                except UnicodeDecodeError:
                    self.wfile.write(b"ERR\n")
                    self.wfile.flush()
                    logger.debug("IPC verb=ERR reason=utf8 bytes=%d", len(line))
                    continue

                if request == "PING":
                    response = b"READY\n" if monitor.enabled else b"STOPPED\n"
                    status = "READY" if monitor.enabled else "STOPPED"
                    logger.debug(
                        "IPC verb=PING status=%s elapsed_ms=%.2f",
                        status,
                        (time.monotonic() - started_at) * 1000.0,
                    )
                elif request == "STATE":
                    if not monitor.enabled:
                        response = b"STOPPED\n"
                        logger.debug(
                            "IPC verb=STATE status=STOPPED elapsed_ms=%.2f",
                            (time.monotonic() - started_at) * 1000.0,
                        )
                    else:
                        try:
                            language = monitor.current_wayland_language()
                        except Exception:
                            language = None
                        tag = language if language in ("en", "ar") else "?"
                        response = f"READY\t{tag}\n".encode("ascii")
                        logger.debug(
                            "IPC verb=STATE status=READY layout=%s elapsed_ms=%.2f",
                            tag,
                            (time.monotonic() - started_at) * 1000.0,
                        )
                elif request == "SHOW":
                    show_window = getattr(monitor, "show_window", None)
                    if show_window is None:
                        response = b"ERR\n"
                        status = "ERR"
                    else:
                        try:
                            show_window()
                            response = b"SHOWN\n"
                            status = "SHOWN"
                        except Exception:
                            response = b"ERR\n"
                            status = "ERR"
                    logger.debug(
                        "IPC verb=SHOW status=%s elapsed_ms=%.2f",
                        status,
                        (time.monotonic() - started_at) * 1000.0,
                    )
                elif request == "RESET":
                    reset_fn = getattr(monitor, "reset_sentence", None)
                    if reset_fn is not None:
                        try:
                            reset_fn()
                        except Exception:
                            pass
                    response = b"OK\n"
                    logger.debug(
                        "IPC verb=RESET status=OK elapsed_ms=%.2f",
                        (time.monotonic() - started_at) * 1000.0,
                    )
                elif request == "LANG":
                    try:
                        language = monitor.current_wayland_language()
                    except Exception:
                        language = None
                    response = (
                        f"LANG\t{language}\n".encode("ascii")
                        if language in ("en", "ar") else b"NONE\n"
                    )
                    logger.debug(
                        "IPC verb=LANG status=%s elapsed_ms=%.2f",
                        language if language in ("en", "ar") else "NONE",
                        (time.monotonic() - started_at) * 1000.0,
                    )
                elif request.startswith("WORD\t"):
                    payload = request[5:]
                    if len(payload.encode("utf-8")) > 2048 or not payload:
                        self.wfile.write(b"ERR\n")
                        self.wfile.flush()
                        logger.debug("IPC verb=WORD status=ERR reason=payload_size")
                        continue
                    parts = payload.split("\t")
                    word = parts[0]
                    if len(parts) > 3 or not word:
                        self.wfile.write(b"ERR\n")
                        self.wfile.flush()
                        logger.debug("IPC verb=WORD status=ERR reason=parts")
                        continue
                    raw_layout = parts[1] if len(parts) >= 2 else None
                    if raw_layout is not None and raw_layout not in ("en", "ar", "?"):
                        self.wfile.write(b"ERR\n")
                        self.wfile.flush()
                        logger.debug("IPC verb=WORD status=ERR reason=layout")
                        continue
                    source_layout = None if raw_layout in (None, "?") else raw_layout
                    boundary = parts[2] if len(parts) == 3 else " "
                    if len(parts) == 3 and len(boundary) != 1:
                        self.wfile.write(b"ERR\n")
                        self.wfile.flush()
                        logger.debug("IPC verb=WORD status=ERR reason=boundary")
                        continue
                    try:
                        if len(parts) == 1:
                            result = monitor.correct_wayland_word(word)
                        elif len(parts) == 2:
                            result = monitor.correct_wayland_word(word, source_layout=source_layout)
                        else:
                            try:
                                result = monitor.correct_wayland_word(
                                    word,
                                    source_layout=source_layout,
                                    boundary=boundary,
                                )
                            except TypeError:
                                result = (
                                    monitor.correct_wayland_word(word, source_layout=source_layout)
                                    if source_layout is not None
                                    else monitor.correct_wayland_word(word)
                                )
                    except Exception:
                        result = None
                    if result is None:
                        response = b"NONE\n"
                        logger.debug(
                            "IPC verb=WORD layout=%s word_len=%d status=NONE elapsed_ms=%.2f",
                            raw_layout or "?",
                            len(word),
                            (time.monotonic() - started_at) * 1000.0,
                        )
                    else:
                        replacement, language, switched = result
                        # Replacements produced by the Arabic/English converter never
                        # contain tabs or line breaks; validate the wire format anyway.
                        if any(char in replacement for char in "\t\r\n"):
                            response = b"ERR\n"
                            logger.debug(
                                "IPC verb=WORD layout=%s word_len=%d status=ERR reason=ctrl",
                                raw_layout or "?",
                                len(word),
                            )
                        else:
                            switch_state = "?" if switched is None else str(int(switched))
                            response = (
                                f"FIX\t{language}\t{switch_state}\t{replacement}\n"
                            ).encode("utf-8")
                            logger.debug(
                                "IPC verb=WORD layout=%s word_len=%d status=FIX target=%s switch=%s elapsed_ms=%.2f",
                                raw_layout or "?",
                                len(word),
                                language,
                                switch_state,
                                (time.monotonic() - started_at) * 1000.0,
                            )
                else:
                    response = b"ERR\n"
                    logger.debug(
                        "IPC verb=UNKNOWN status=ERR bytes=%d",
                        len(line),
                    )
                self.wfile.write(response)
                self.wfile.flush()
        except OSError:
            return


if hasattr(socketserver, "ThreadingUnixStreamServer"):
    class _ThreadedUnixServer(socketserver.ThreadingUnixStreamServer):
        daemon_threads = True
        allow_reuse_address = False
else:
    _ThreadedUnixServer = None


class WaylandCorrectionServer:
    """Expose local same-user word correction and control through a Unix domain socket."""

    def __init__(self, monitor, socket_name: str = "correction.sock"):
        self.monitor = monitor
        self.path = socket_path(socket_name)
        self.server = None
        self.thread = None
        self._socket_identity = None
        self._lock = threading.Lock()

    def start(self):
        with self._lock:
            if self.server is not None:
                return
            if not hasattr(socket, "AF_UNIX") or _ThreadedUnixServer is None:
                raise RuntimeError("مقابس Unix غير متاحة على هذا النظام")
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            parent_stat = self.path.parent.lstat()
            if not stat.S_ISDIR(parent_stat.st_mode) or parent_stat.st_uid != os.getuid():
                raise RuntimeError(f"مجلد مقبس Wayland غير آمن: {self.path.parent}")
            os.chmod(self.path.parent, 0o700)
            self._remove_stale_socket()
            server = _ThreadedUnixServer(str(self.path), _RequestHandler)
            server.monitor = self.monitor
            os.chmod(self.path, 0o600)
            socket_stat = self.path.lstat()
            self._socket_identity = (socket_stat.st_dev, socket_stat.st_ino)
            self.server = server
            self.thread = threading.Thread(
                target=server.serve_forever,
                kwargs={"poll_interval": 0.2},
                name="MultilangWaylandIPC",
                daemon=True,
            )
            self.thread.start()

    def stop(self):
        with self._lock:
            server, thread = self.server, self.thread
            self.server = None
            self.thread = None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None and thread.is_alive():
            thread.join(timeout=2)
        self._unlink_owned_socket()

    def _remove_stale_socket(self):
        try:
            existing = self.path.lstat()
        except FileNotFoundError:
            return
        if not stat.S_ISSOCK(existing.st_mode):
            raise RuntimeError(f"المسار موجود وليس مقبساً: {self.path}")
        if existing.st_uid != os.getuid():
            raise RuntimeError("مقبس Multilang الموجود ليس ملكاً للمستخدم الحالي")

        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            probe.settimeout(0.2)
            probe.connect(str(self.path))
        except OSError as exc:
            if exc.errno not in (errno.ECONNREFUSED, errno.ENOENT, errno.ECONNRESET):
                raise RuntimeError(f"تعذّر فحص مقبس Multilang: {exc}") from exc
        else:
            raise RuntimeError("خدمة Multilang تعمل بالفعل")
        finally:
            probe.close()

        current = self.path.lstat()
        if (current.st_dev, current.st_ino) == (existing.st_dev, existing.st_ino):
            self.path.unlink()

    def _unlink_owned_socket(self):
        identity = self._socket_identity
        self._socket_identity = None
        if identity is None:
            return
        try:
            current = self.path.lstat()
        except FileNotFoundError:
            return
        if stat.S_ISSOCK(current.st_mode) and (current.st_dev, current.st_ino) == identity:
            self.path.unlink()
