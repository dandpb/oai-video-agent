import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import agent
from media import decode


@unittest.skipUnless(os.name == "nt", "Native Windows APIs")
class WindowsTests(unittest.TestCase):
    def test_window_owner_change_never_exposes_display(self):
        import windows_media as w

        with (
            patch.object(w, "unlocked"),
            patch.object(w, "target", return_value=(2, "other")),
            patch.object(w.ImageGrab, "grab") as display,
        ):
            with self.assertRaisesRegex(RuntimeError, "owner changed"):
                w.picture(100, (1, "expected"))
            display.assert_not_called()

    def test_invalid_window_is_not_a_display_request(self):
        import windows_media as w

        with patch.object(w, "unlocked"), patch.object(w.ImageGrab, "grab") as display:
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                w.picture("0")
            display.assert_not_called()

    def test_automation_needs_fresh_geometry_and_foreground(self):
        import steer_windows as s

        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(s, "STORE", Path(d)),
            patch.object(
                s, "geometry", return_value={"hwnd": 1, "rect": [0, 0, 30, 30]}
            ),
            patch.object(s, "controls", return_value=[]),
        ):
            key = s.snapshot(1, ax_only=True)["snapshot"]
            self.assertEqual(s.restore(key)["hwnd"], 1)
            with patch.object(
                s, "geometry", return_value={"hwnd": 1, "rect": [1, 1, 31, 31]}
            ):
                with self.assertRaises(ValueError):
                    s.restore(key)
            with patch.object(s.time, "time", return_value=10**11):
                with self.assertRaises(ValueError):
                    s.restore(key)
            with (
                patch.object(s.win32gui, "GetForegroundWindow", return_value=2),
                patch.object(s.win32api, "keybd_event") as event,
            ):
                with self.assertRaises(RuntimeError):
                    s.hotkey("ctrl+a", 1)
                event.assert_not_called()

    def test_calculator_never_types_after_focus_loss(self):
        import windows_media as w

        with (
            patch.object(w, "unlocked"),
            patch.object(w, "is_calculator", return_value=True),
            patch.object(w.win32gui, "GetForegroundWindow", return_value=2),
        ):
            with self.assertRaisesRegex(RuntimeError, "focus"):
                w.calculator("enter", "1")

    def test_native_pi_and_explicit_herdr(self):
        parse = agent.options().parse_args
        self.assertEqual(parse(["watch", "display"]).agents, "pi")
        self.assertEqual(
            parse(["live", "display", "1", "--agents", "herdr"]).agents, "herdr"
        )

    def test_sapi_synthesizes_literal_input(self):
        import windows_media as w

        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "question.wav"
            w.synthesize(output, "Is two < three?")
            self.assertTrue(any(decode(output)))

    def test_real_arrows_include_extended_flag_on_press_and_release(self):
        from unittest.mock import call

        import steer_windows as s

        with (
            patch.object(s, "foreground"),
            patch.object(s.win32api, "keybd_event") as event,
        ):
            for name, vk, scan in (
                ("left", 37, 75),
                ("right", 39, 77),
                ("up", 38, 72),
                ("down", 40, 80),
            ):
                event.reset_mock()
                s.hotkey(name, 1)
                self.assertEqual(
                    event.call_args_list, [call(vk, scan, 1, 0), call(vk, scan, 3, 0)]
                )

    def test_displacement_needs_multiple_matching_regions_and_direction(self):
        from PIL import Image, ImageDraw

        from windows_actions import motion

        raw = Image.effect_noise((900, 600), 60)
        moved = Image.new("L", raw.size)
        moved.paste(raw, (-45, 0))
        self.assertTrue(motion(raw, moved, "right")["movement_confirmed"])
        self.assertFalse(motion(raw, moved, "left")["movement_confirmed"])
        self.assertTrue(motion(moved, raw, "left")["movement_confirmed"])
        anim = raw.copy()
        ImageDraw.Draw(anim).rectangle((380, 220, 530, 385), fill=255)
        self.assertFalse(motion(raw, anim, "right")["movement_confirmed"])
        self.assertFalse(motion(raw, raw, "left")["movement_confirmed"])

    def test_cancelled_or_unfocused_step_never_sends(self):
        from contextlib import nullcontext
        from threading import Event

        from windows_actions import otclient_step

        stop = Event()
        stop.set()
        meta = {"app": "otclient.exe", "pid": 34}
        with (
            patch("steer_windows.geometry", return_value=meta),
            patch("windows_media.frames", return_value=nullcontext(lambda: None)),
            patch("win32api.GetAsyncKeyState", return_value=0),
            patch("steer_windows.hotkey") as key,
            patch("win32gui.GetForegroundWindow", return_value=10),
        ):
            with self.assertRaisesRegex(RuntimeError, "Session ended"):
                otclient_step("left", 10, stop)
            with self.assertRaisesRegex(RuntimeError, "Foreground"):
                otclient_step("right", 11)
            key.assert_not_called()

    def test_echo_gate_reopens_and_ignores_silent_remote_frames(self):
        from media import BLOCK, Voice

        voice = Voice()
        with patch("media.time.monotonic", return_value=10) as clock:
            voice.playback(bytes(BLOCK))
            voice.microphone(b"user")
            self.assertEqual(voice.blocks.get_nowait(), b"user")
            voice.playback(b"\x00\x10" * (BLOCK // 2), 0.1)
            clock.return_value = 10.32
            voice.playback(bytes(BLOCK))
            voice.microphone(b"echo")
            self.assertTrue(voice.blocks.empty())
            clock.return_value = 10.45
            voice.microphone(b"next")
            self.assertEqual(voice.blocks.get_nowait(), b"next")
            self.assertEqual(voice.echo_blocks, 1)

    def test_luna_backend_and_dashboard_are_windows_pi_only(self):
        from live import session_config

        with patch.dict(os.environ, {"LIVE_BACKEND_MODEL": ""}):
            config = session_config("pi", windows=True)
            backend = config["delegation"]["responses"]
            self.assertEqual(config["model"], "gpt-live-1.2")
            self.assertEqual(backend["model"], "gpt-6-luna")
            self.assertTrue(
                {"otclient_step", "open_live_dashboard"}
                <= {t["name"] for t in backend["tools"]}
            )
            self.assertNotIn(
                "otclient_step", str(session_config("herdr", windows=True))
            )

    def test_dashboard_rejects_other_local_page(self):
        from threading import Event

        from windows_actions import open_live_dashboard

        stop = Event()
        stop.set()
        with (
            patch("windows_actions.httpx.Client") as client,
            patch("webbrowser.open") as browser,
        ):
            client.return_value.__enter__.return_value.get.return_value.content = (
                b"Voz e tela"
            )
            with self.assertRaisesRegex(RuntimeError, "Session ended"):
                open_live_dashboard(stop)
            browser.assert_not_called()

    def test_chrome_omnibox_wins_over_stale_document_focus_only(self):
        from steer_windows import typing_target

        address = {
            "id": "E17",
            "role": "Edit",
            "automationId": "view_1012",
            "focused": True,
            "password": False,
            "rect": [1, 2, 3, 4],
            "className": "OmniboxViewViews",
        }
        document = {
            **address,
            "id": "E64",
            "role": "Document",
            "automationId": "RootWebArea",
            "className": "",
        }
        elements = [address, document, {**document, "id": "E65"}]
        snap = {"elements": elements, "app": "chrome.exe"}
        self.assertEqual(typing_target(snap, elements, "E17"), address)
        self.assertEqual(typing_target(snap, elements, None), address)
        for field in (
            dict(address, password=True),
            dict(address, focused=False),
            dict(address, rect=[]),
            dict(address, className="Textfield"),
        ):
            with self.assertRaises(ValueError):
                typing_target(snap, [field, document], "E17")
        for other in (dict(address, id="E18"), dict(document, password=True)):
            with self.assertRaises(ValueError):
                typing_target(snap, [address, other], "E17")
        with self.assertRaises(ValueError):
            typing_target(snap, elements, "E64")
        with self.assertRaises(ValueError):
            typing_target(dict(snap, app="other.exe"), elements, None)
