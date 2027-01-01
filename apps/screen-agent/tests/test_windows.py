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
