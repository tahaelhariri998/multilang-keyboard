import os
import platform
import socket
import socketserver
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import layout_switcher
import main
import wayland_backend
from wayland_backend import WaylandCorrectionServer
from windows_backend import VK_SPACE, WM_KEYDOWN, WindowsKeyboardHook


class WindowsBackendEnhancementTests(unittest.TestCase):
    def test_lam_alef_counts_two_backspaces_and_single_backspace_keeps_lam(self):
        monitor = main.TypingMonitor(lambda _status: None)
        monitor.enabled = True
        monitor.native_character("لا")
        monitor.native_character("خ")
        self.assertEqual(monitor.buffer, "لاخ")
        self.assertEqual(monitor.backspace_count, 3)

        monitor.native_backspace()
        self.assertEqual(monitor.buffer, "لا")
        self.assertEqual(monitor.backspace_count, 2)

        monitor.native_backspace()
        self.assertEqual(monitor.buffer, "ل")
        self.assertEqual(monitor.backspace_count, 1)

    def test_digits_clear_buffer_and_are_not_captured_on_windows_hook(self):
        received = []
        cleared = []
        monitor = SimpleNamespace(
            native_character=received.append,
            native_backspace=Mock(),
            finish_native_word=Mock(return_value=False),
            clear_buffer=lambda: cleared.append(True),
        )
        hook = WindowsKeyboardHook(monitor)

        class FakeUser32:
            def GetForegroundWindow(self):
                return 42

            def GetWindowThreadProcessId(self, _hwnd, _pid):
                return 10

            def GetKeyboardLayout(self, _tid):
                return 0x0409

            def GetKeyboardState(self, _state):
                return 1

            def GetAsyncKeyState(self, _vk):
                return 0

            def ToUnicodeEx(self, vk, _scan, _state, output, _cap, _flags, _layout):
                output[0] = chr(vk)
                return 1

        hook.user32 = FakeUser32()
        hook.last_hwnd = 42
        hook._handle_event(WM_KEYDOWN, SimpleNamespace(vkCode=ord("5"), scanCode=6))
        self.assertEqual(received, [])
        self.assertTrue(cleared)
        # Suffix right after digit must not be captured until a word-break reset arrives.
        hook._handle_event(WM_KEYDOWN, SimpleNamespace(vkCode=ord("A"), scanCode=30))
        self.assertEqual(received, [])
        hook._handle_event(WM_KEYDOWN, SimpleNamespace(vkCode=VK_SPACE, scanCode=57))
        hook._handle_event(WM_KEYDOWN, SimpleNamespace(vkCode=ord("B"), scanCode=48))
        self.assertEqual(received, ["B"])

    def test_shifted_arabic_ligature_preserves_two_backspaces_and_reconciles_modifiers(self):
        monitor = main.TypingMonitor(lambda _status: None)
        monitor.enabled = True
        hook = WindowsKeyboardHook(monitor)

        class FakeUser32:
            def GetForegroundWindow(self):
                return 77

            def GetWindowThreadProcessId(self, _hwnd, _pid):
                return 11

            def GetKeyboardLayout(self, _tid):
                return 0x0401

            def GetKeyboardState(self, _state):
                return 1

            def GetAsyncKeyState(self, _vk):
                return 0

            def LoadKeyboardLayoutW(self, _name, _flags):
                return 0x0409

            def ToUnicodeEx(self, vk, _scan, _state, output, _cap, _flags, layout):
                if layout == 0x0401 and vk == 0x47:
                    output[0], output[1] = "ل", "أ"
                    return 2
                output[0] = "G" if vk == 0x47 else chr(vk).lower()
                return 1

        hook.user32 = FakeUser32()
        # Simulate stale Alt modifier captured just now (<3s); next key must reconcile immediately.
        hook.modifiers_down.add(0xA4)
        hook.modifier_down_at = time.monotonic()
        hook.shift_keys_down.add(0xA0)
        hook.shift_down_at = time.monotonic()
        hook._handle_event(WM_KEYDOWN, SimpleNamespace(vkCode=0x47, scanCode=34))
        self.assertEqual(hook.modifiers_down, set())
        self.assertEqual(monitor.buffer, "G")
        self.assertEqual(monitor.backspace_count, 2)
        monitor.native_backspace()
        self.assertEqual(monitor.buffer, "g")
        self.assertEqual(monitor.backspace_count, 1)

    def test_hwnd_change_and_vk_bounds_are_safe_in_windows_hook(self):
        received = []
        cleared = []
        monitor = SimpleNamespace(
            native_character=received.append,
            native_backspace=Mock(),
            finish_native_word=Mock(return_value=False),
            clear_buffer=lambda: cleared.append(True),
        )
        hook = WindowsKeyboardHook(monitor)

        class FakeUser32:
            def __init__(self):
                self.hwnd = 10

            def GetForegroundWindow(self):
                return self.hwnd

            def GetWindowThreadProcessId(self, _hwnd, _pid):
                return 10

            def GetKeyboardLayout(self, _tid):
                return 0x0C01  # Egyptian Arabic primary lang ID 0x01

            def GetKeyboardState(self, _state):
                return 1

            def GetAsyncKeyState(self, _vk):
                return 0

            def LoadKeyboardLayoutW(self, _name, _flags):
                return 0x0409

            def ToUnicodeEx(self, vk, _scan, _state, output, _cap, _flags, _layout):
                if vk > 255:
                    return 0
                output[0] = "a"
                return 1

        user32 = FakeUser32()
        hook.user32 = user32
        hook.last_hwnd = 10
        # Oversized VK code should not raise IndexError.
        hook._handle_event(WM_KEYDOWN, SimpleNamespace(vkCode=300, scanCode=0))
        # Window switch clears buffer.
        user32.hwnd = 20
        hook._handle_event(WM_KEYDOWN, SimpleNamespace(vkCode=ord("A"), scanCode=30))
        self.assertTrue(cleared)
        self.assertEqual(hook._active_layout_id(20) & 0x03FF, 0x01)

    def test_non_blocking_async_layout_worker_runs_switch_off_hook(self):
        statuses = []
        done = threading.Event()
        monitor = main.TypingMonitor(lambda msg: (statuses.append(msg), done.set()))
        monitor.enabled = True
        monitor.switcher.switch = Mock(return_value=True)

        hook = WindowsKeyboardHook(monitor)
        hook.queue_replacement = Mock(return_value=True)
        hook.switch_queue = __import__("queue").Queue()
        worker = threading.Thread(target=hook._layout_worker, daemon=True)
        worker.start()

        try:
            monitor.listener = hook
            monitor.buffer = "اثممخ"
            monitor.buffer_units = list("اثممخ")
            monitor.backspace_count = 5

            self.assertTrue(monitor.finish_native_word(" ", hwnd=55))
            # Crucial guarantee: hook callback never calls switcher.switch synchronously.
            monitor.switcher.switch.assert_not_called()

            monitor.native_replacement_complete(True)
            self.assertTrue(done.wait(timeout=2))
            monitor.switcher.switch.assert_called_once_with("en", hwnd=55)
            self.assertIn("English", statuses[-1])
        finally:
            hook.switch_queue.put(None)
            worker.join(timeout=2)

    def test_windows_python_hook_spellcheck_skips_switch_and_resets_sentence(self):
        statuses = []
        monitor = main.TypingMonitor(statuses.append)
        monitor.enabled = True
        monitor.switcher.switch = Mock(return_value=True)

        class FakeUser32:
            def __init__(self):
                self.hwnd = 55

            def GetForegroundWindow(self):
                return self.hwnd

            def GetWindowThreadProcessId(self, _hwnd, _pid):
                return 10

            def GetKeyboardLayout(self, _tid):
                return 0x0409

            def GetKeyboardState(self, _state):
                return 1

            def GetAsyncKeyState(self, _vk):
                return 0

            def ToUnicodeEx(self, vk, _scan, _state, output, _cap, _flags, _layout):
                output[0] = chr(vk).lower()
                return 1

        hook = WindowsKeyboardHook(monitor)
        hook.user32 = FakeUser32()
        hook.queue_replacement = Mock(return_value=True)
        hook.enqueue_layout_switch = Mock()
        monitor.listener = hook

        monitor.buffer = "teh"
        monitor.buffer_units = list("teh")
        monitor.backspace_count = 3
        self.assertTrue(monitor.finish_native_word(" ", hwnd=55))
        self.assertFalse(monitor.pending_layout_switch_requested)
        monitor.native_replacement_complete(True)
        hook.enqueue_layout_switch.assert_not_called()
        monitor.switcher.switch.assert_not_called()
        self.assertEqual(statuses[-1], "تم تصحيح الكلمة إملائياً")

        # Window change clears active sentence context.
        monitor.evaluate_word("hello", boundary=".")
        self.assertTrue(monitor._after_sentence_end)
        hook.last_hwnd = 55
        hook.user32.hwnd = 56
        hook._handle_event(WM_KEYDOWN, SimpleNamespace(vkCode=ord("A"), scanCode=30))
        self.assertFalse(monitor._after_sentence_end)


class X11AndLayoutSwitcherTests(unittest.TestCase):
    def test_x11_replacement_pastes_before_switching_layout(self):
        monitor = main.TypingMonitor(lambda _status: None)
        events = []

        class FakeController:
            def press(self, key):
                events.append(("press", key))

            def release(self, key):
                events.append(("release", key))

            def pressed(self, key):
                class Ctx:
                    def __enter__(self_inner):
                        events.append(("hold", key))

                    def __exit__(self_inner, *_args):
                        events.append(("unhold", key))

                return Ctx()

            def type(self, text):
                events.append(("type", text))

        def record_switch(lang):
            events.append(("switch", lang))
            return True

        monitor.switcher.switch = record_switch
        with patch.object(main.keyboard, "Controller", return_value=FakeController()), patch.object(
            main.pyperclip, "paste", return_value="prev"
        ), patch.object(main.pyperclip, "copy") as copy_mock, patch.object(main.time, "sleep"):
            monitor._replace_typed_word(4, "سلام ", "ar", True)

        paste_idx = events.index(("hold", main.keyboard.Key.ctrl))
        switch_idx = events.index(("switch", "ar"))
        self.assertLess(paste_idx, switch_idx)
        copy_mock.assert_any_call("سلام ")
        copy_mock.assert_any_call("prev")

    def test_x11_clipboard_failure_falls_back_to_controller_type(self):
        monitor = main.TypingMonitor(lambda _status: None)
        typed = []

        class FakeController:
            def press(self, _key):
                pass

            def release(self, _key):
                pass

            def type(self, text):
                typed.append(text)

        monitor.switcher.switch = Mock(return_value=True)
        with patch.object(main.keyboard, "Controller", return_value=FakeController()), patch.object(
            main.pyperclip, "paste", side_effect=RuntimeError("no xclip")
        ), patch.object(main.time, "sleep"):
            monitor._replace_typed_word(3, "hi ", "en", True)

        self.assertEqual(typed, ["hi "])

    def test_spellcheck_fix_does_not_switch_layout_on_x11_or_rust(self):
        statuses = []
        monitor = main.TypingMonitor(statuses.append)
        monitor.switcher.switch = Mock(return_value=True)

        # Rust bridge preserves switch flag=0 for spelling fixes and 0x100 for layout fixes.
        import ctypes
        from rust_backend import RustKeyboardHook

        bridge = RustKeyboardHook(monitor)
        for word, expected_lang_bits in (("teh", 1), ("اثممخ", 0x101)):
            raw = word.encode("utf-8")
            wbuf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            obuf = (ctypes.c_ubyte * 64)()
            olen = ctypes.c_size_t()
            tlang = ctypes.c_uint32()
            res = bridge._correction_ref(
                wbuf, len(raw), obuf, len(obuf), ctypes.pointer(olen), ctypes.pointer(tlang)
            )
            self.assertEqual(res, 1)
            self.assertEqual(tlang.value, expected_lang_bits)

        # X11 _finish_word passes switch_requested=False so layout switcher is not invoked.
        with patch.object(main.keyboard, "Controller") as ctrl_cls, patch.object(
            main.pyperclip, "paste", side_effect=RuntimeError("no xclip")
        ), patch.object(main.time, "sleep"):
            ctrl = Mock()
            ctrl_cls.return_value = ctrl
            monitor._replace_typed_word(3, "the ", "en", False, "spelling")
        monitor.switcher.switch.assert_not_called()
        self.assertEqual(statuses[-1], "تم تصحيح الكلمة إملائياً")

    def test_x11_on_press_excludes_digits_and_handles_two_char_backspace(self):
        monitor = main.TypingMonitor(lambda _status: None)
        monitor.enabled = True
        monitor._on_press(SimpleNamespace(char="لا"))
        self.assertEqual(monitor.backspace_count, 2)
        monitor._on_press(main.keyboard.Key.backspace)
        self.assertEqual(monitor.buffer, "ل")
        self.assertEqual(monitor.backspace_count, 1)
        monitor._on_press(SimpleNamespace(char="7"))
        self.assertEqual(monitor.buffer, "")
        self.assertEqual(monitor.backspace_count, 0)
        # Immediately following digit, letters are skipped until a boundary resets state.
        monitor._on_press(SimpleNamespace(char="a"))
        self.assertEqual(monitor.buffer, "")
        monitor._on_press(main.keyboard.Key.space)
        monitor._on_press(SimpleNamespace(char="ب"))
        monitor._on_press(SimpleNamespace(char="\u064e"))  # fatha stays inside word
        self.assertEqual(monitor.buffer, "ب\u064e")
        # Stale Alt modifier clears when released under any modifier alias.
        monitor._on_press(main.keyboard.Key.alt_l)
        self.assertTrue(monitor.modifier_keys)
        monitor._on_release(main.keyboard.Key.alt_r)
        self.assertFalse(monitor.modifier_keys)

    def test_layout_matches_arabic_variants(self):
        for variant in ("ara", "ar", "sy", "eg", "ara(digits)", "ara+digits", "Sy"):
            self.assertTrue(layout_switcher._layout_matches(variant, "ar"))
        for variant in ("us", "en", "gb", "uk", "ie", "us(intl)"):
            self.assertTrue(layout_switcher._layout_matches(variant, "en"))
        self.assertFalse(layout_switcher._layout_matches("fr", "ar"))

    def test_windows_layout_switcher_uses_installed_primary_lang_id(self):
        from ctypes import wintypes

        posted = []

        class FakeUser32:
            def __init__(self):
                self.current = 0x0409  # US English

            def GetForegroundWindow(self):
                return 777

            def GetWindowThreadProcessId(self, _hwnd, _pid):
                return 888

            def GetKeyboardLayout(self, _tid):
                return self.current

            def GetKeyboardLayoutList(self, count, buf):
                installed = [0x0409, 0x0C01]  # US + Arabic Egypt
                if count == 0:
                    return len(installed)
                for idx, val in enumerate(installed):
                    buf[idx] = val
                return len(installed)

            def LoadKeyboardLayoutW(self, *_args):
                raise AssertionError("Should not load 0401 when 0C01 is already installed")

            def GetGUIThreadInfo(self, _tid, _ptr):
                return 0

            def PostMessageW(self, hwnd, msg, wparam, lparam):
                posted.append((hwnd, msg, wparam, lparam))
                self.current = 0x0C01
                return 1

        class _Callable:
            def __init__(self, fn):
                self._fn = fn
                self.restype = None
                self.argtypes = None

            def __call__(self, *args):
                return self._fn(*args)

        fake = FakeUser32()
        lib = SimpleNamespace(**{
            fn: _Callable(getattr(fake, fn))
            for fn in (
                "LoadKeyboardLayoutW",
                "GetForegroundWindow",
                "GetWindowThreadProcessId",
                "GetKeyboardLayout",
                "GetKeyboardLayoutList",
                "GetGUIThreadInfo",
                "PostMessageW",
            )
        })

        with patch.object(layout_switcher.ctypes, "WinDLL", return_value=lib, create=True):
            self.assertTrue(layout_switcher.LayoutSwitcher._switch_windows("ar"))
        self.assertEqual(len(posted), 1)
        self.assertEqual(posted[0][3] & 0x03FF, 0x01)


class WaylandServerAndCliTests(unittest.TestCase):
    @unittest.skipUnless(
        os.name == "posix" and hasattr(socketserver, "ThreadingUnixStreamServer"),
        "Unix domain socket server is POSIX-only",
    )
    def test_wayland_ipc_supports_state_and_show_and_handles_bad_input(self):
        old_runtime = os.environ.get("XDG_RUNTIME_DIR")
        shown = []
        with tempfile.TemporaryDirectory() as runtime:
            os.environ["XDG_RUNTIME_DIR"] = runtime
            monitor = SimpleNamespace(
                enabled=True,
                current_wayland_language=lambda: "ar",
                correct_wayland_word=lambda word: ("right", "en", None) if word == "قهلاف" else None,
                show_window=lambda: shown.append(True),
            )
            server = WaylandCorrectionServer(monitor)
            try:
                server.start()
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                    client.settimeout(1)
                    client.connect(str(server.path))
                    with client.makefile("rb") as reader:
                        client.sendall(b"STATE\nWORD\t\xd9\x82\xd9\x87\xd9\x84\xd8\xa7\xd9\x81\nUNKNOWN\nSHOW\n")
                        self.assertEqual(reader.readline(), b"READY\tar\n")
                        self.assertEqual(reader.readline(), b"FIX\ten\t?\tright\n")
                        self.assertEqual(reader.readline(), b"ERR\n")
                        self.assertEqual(reader.readline(), b"SHOWN\n")
                self.assertEqual(shown, [True])
                self.assertTrue(wayland_backend.show_running_instance())
            finally:
                server.stop()
                if old_runtime is None:
                    os.environ.pop("XDG_RUNTIME_DIR", None)
                else:
                    os.environ["XDG_RUNTIME_DIR"] = old_runtime

    @unittest.skipUnless(
        os.name == "posix" and hasattr(socketserver, "ThreadingUnixStreamServer"),
        "Unix domain socket server is POSIX-only",
    )
    def test_wayland_ipc_forwards_optional_source_layout(self):
        old_runtime = os.environ.get("XDG_RUNTIME_DIR")
        with tempfile.TemporaryDirectory() as runtime:
            os.environ["XDG_RUNTIME_DIR"] = runtime
            monitor = main.TypingMonitor(lambda _status: None)
            monitor.enabled = True
            server = WaylandCorrectionServer(monitor)
            try:
                server.start()
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                    client.settimeout(1)
                    client.connect(str(server.path))
                    with client.makefile("rb") as reader:
                        client.sendall(
                            b"WORD\tHELLO\tar\n"
                            b"WORD\tHELLO\n"
                            b"WORD\tHELLO\tbad\n"
                            b"WORD\tteh\ten\t \n"
                            b"WORD\tworld\ten\t.\n"
                            b"WORD\tthis\ten\t \n"
                            b"RESET\n"
                            b"WORD\tthis\ten\t \n"
                        )
                        self.assertEqual(reader.readline(), b"FIX\ten\t1\tHELLO\n")
                        self.assertEqual(reader.readline(), b"NONE\n")
                        self.assertEqual(reader.readline(), b"ERR\n")
                        self.assertEqual(reader.readline(), b"FIX\ten\t0\tthe\n")
                        self.assertEqual(reader.readline(), b"NONE\n")
                        self.assertEqual(reader.readline(), b"FIX\ten\t0\tThis\n")
                        self.assertEqual(reader.readline(), b"OK\n")
                        self.assertEqual(reader.readline(), b"NONE\n")
            finally:
                server.stop()
                if old_runtime is None:
                    os.environ.pop("XDG_RUNTIME_DIR", None)
                else:
                    os.environ["XDG_RUNTIME_DIR"] = old_runtime

    @unittest.skipUnless(
        os.name == "posix" and hasattr(socketserver, "ThreadingUnixStreamServer"),
        "Unix domain socket server is POSIX-only",
    )
    def test_wayland_ipc_keepalive_context_two_letter_and_kde_xkb_heal(self):
        self.assertGreaterEqual(wayland_backend._RequestHandler.idle_timeout, 60.0)
        old_runtime = os.environ.get("XDG_RUNTIME_DIR")
        with tempfile.TemporaryDirectory() as runtime:
            os.environ["XDG_RUNTIME_DIR"] = runtime
            monitor = main.TypingMonitor(lambda _status: None)
            monitor.enabled = True
            # Standalone 2-letter token remains untouched; Arabic sentence context unlocks it.
            self.assertEqual(monitor.evaluate_word("i,"), (None, None, False, ""))

            healed = threading.Event()
            healed_langs = []

            def fake_heal(lang):
                healed_langs.append(lang)
                healed.set()
                return True

            monitor.switcher._switch_kde_xkb_only = fake_heal
            with patch.dict(
                os.environ,
                {"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "KDE"},
            ), patch.object(platform, "system", return_value="Linux"):
                res = monitor.correct_wayland_word("اثممخ", source_layout="en", boundary=" ")
                self.assertEqual(res, ("hello", "en", True))
                self.assertTrue(healed.wait(timeout=2))
                self.assertEqual(healed_langs, ["en"])

            server = WaylandCorrectionServer(monitor)
            try:
                server.start()
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                    client.settimeout(5)
                    client.connect(str(server.path))
                    with client.makefile("rb") as reader:
                        client.sendall(b"RESET\n")
                        self.assertEqual(reader.readline(), b"OK\n")
                        # Sleep past the old 2.0s server socket timeout to prove keepalive works.
                        time.sleep(2.1)
                        client.sendall(
                            b"WORD\t\xd9\x87\xd8\xb0\xd8\xa7\tar\t \n"
                            b"WORD\ti,\tar\t \n"
                            b"WORD\t\xd8\xa7\xd8\xab\xd9\x85\xd9\x85\xd8\xae\tar\t \n"
                        )
                        self.assertEqual(reader.readline(), b"NONE\n")
                        self.assertEqual(reader.readline(), "FIX\tar\t1\tهو\n".encode("utf-8"))
                        self.assertEqual(reader.readline(), b"FIX\ten\t1\thello\n")
            finally:
                server.stop()
                if old_runtime is None:
                    os.environ.pop("XDG_RUNTIME_DIR", None)
                else:
                    os.environ["XDG_RUNTIME_DIR"] = old_runtime

    def test_ui_text_only_reshapes_on_linux(self):
        with patch.object(platform, "system", return_value="Windows"):
            self.assertEqual(main.ui_text("مرحبا"), "مرحبا")

    def test_cli_self_test_and_version_succeed(self):
        self.assertEqual(main.run_self_test(), 0)
        self.assertEqual(main.main_cli(["--self-test"]), 0)
        with self.assertRaises(SystemExit) as ctx:
            main.main_cli(["--version"])
        self.assertEqual(ctx.exception.code, 0)

    def test_cli_handles_none_stdout_and_stderr_when_windowed(self):
        with patch.object(sys, "stdout", None), patch.object(sys, "stderr", None):
            self.assertEqual(main.main_cli(["--self-test"]), 0)
            with self.assertRaises(SystemExit) as ctx:
                main.main_cli(["--version"])
            self.assertEqual(ctx.exception.code, 0)

    def test_gui_app_settings_and_checker_tab_roundtrip(self):
        import settings as settings_mod

        try:
            root = main.tk.Tk()
            root.withdraw()
        except Exception as exc:
            self.skipTest(f"Tk display unavailable: {exc}")

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(os.environ, {settings_mod.CONFIG_DIR_ENV: tmpdir}):
                app = main.App(root)
                try:
                    app.checker_text.insert("1.0", "teh wrold مرحبا")
                    app.run_text_check()
                    self.assertTrue(app._current_issues)

                    app.fix_all_text()
                    self.assertEqual(
                        app.checker_text.get("1.0", "end-1c"),
                        "The world مرحبا",
                    )

                    # Verify Arabic remains logical UTF-8 inside Text and custom dictionary.
                    app.checker_text.delete("1.0", "end")
                    app.checker_text.insert("1.0", "كلمهخاصه")
                    app._add_word_to_dict("كلمهخاصه")
                    self.assertIn("كلمهخاصه", app.settings.custom_dictionary)
                finally:
                    root.destroy()


if __name__ == "__main__":
    unittest.main()
