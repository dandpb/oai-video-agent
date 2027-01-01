import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, call, patch

import chrome_windows as chrome


class AddressTests(unittest.TestCase):
    def test_domain_port_path_query_and_fragment(self):
        self.assertEqual(chrome.destination("Example.COM"), "https://example.com/")
        self.assertEqual(
            chrome.destination("localhost:8088/teste"), "http://localhost:8088/teste"
        )
        url = "https://example.com/A%20B?x=1&y=2#area"
        self.assertEqual(chrome.destination(url), url)
        self.assertTrue(chrome.same_address(url, url))
        for other in (
            url.replace("A", "a"),
            url[:-1],
            url.replace("y=2", "y=3"),
            url.replace(".com", ".org"),
            "",
        ):
            self.assertFalse(chrome.same_address(url, other))
        self.assertFalse(
            chrome.same_address(
                "http://localhost:8088/teste", "http://localhost:8088/test"
            )
        )

    def test_invalid_input_never_becomes_a_search_or_command(self):
        for text in (
            "",
            "search terms",
            "javascript:alert(1)",
            "data:text/plain,Hi",
            "chrome://flags",
            "ftp://example.com",
            "https://u:p@example.com/",
            "file://server/test.html",
            "example.com\\nsecond.example",
            "https://example.com:abc/path",
            "https://example.com\\\\evil",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                chrome.destination(text)

    @unittest.skipUnless(os.name == "nt", "Windows paths")
    def test_explicit_local_diagram_path(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "Mapa local #1.html"
            p.write_text("<title>map</title>")
            self.assertEqual(chrome.destination(str(p)), p.as_uri())
            self.assertEqual(chrome.destination(p.as_uri()), p.as_uri())
            with self.assertRaises(ValueError):
                chrome.destination(str(p.with_suffix(".exe")))

    def test_document_value_independent_of_address_field(self):
        control = Mock()
        control.element_info.control_type = "Edit"
        control.iface_value.CurrentValue = "https://example.com/"
        doc = control.parent()
        doc.element_info.control_type = "Document"
        doc.element_info.automation_id = "RootWebArea"
        doc.iface_value.CurrentValue = "https://example.org/"
        doc.parent().element_info.class_name = "Chrome_WidgetWin_1"
        with patch.object(chrome, "focused_control", return_value=control):
            self.assertEqual(chrome.document_address(1), "https://example.org/")

    def test_wrong_control_or_changed_focus_is_rejected(self):
        control = Mock()
        control.element_info.control_type = "Edit"
        control.element_info.class_name = "OmniboxViewViews"
        control.element_info.automation_id = "view_1012"
        control.iface_value.CurrentIsReadOnly = False
        control.parent().element_info.class_name = "LocationBarView"
        with patch.object(chrome, "focused_control", return_value=control):
            self.assertIs(chrome.address_field(1, "view_1012"), control)
            self.assertIsNone(chrome.address_field(1, "other"))
            control.parent().element_info.class_name = "RootWebArea"
            self.assertIsNone(chrome.address_field(1))

    @unittest.skipUnless(os.name == "nt", "Windows input")
    def test_mismatch_does_not_submit(self):
        edit = Mock()
        edit.iface_value.CurrentValue = ""
        with (
            patch.object(chrome, "choose_window", return_value=1),
            patch.object(chrome, "address_field", return_value=edit),
            patch("win32api.GetAsyncKeyState", return_value=0),
            patch("steer_windows.foreground"),
            patch("steer_windows.hotkey") as keys,
            self.assertRaisesRegex(RuntimeError, "did not match"),
        ):
            chrome.navigate("example.com")
        self.assertEqual(keys.call_args_list, [call("ctrl+t", 1)])
        edit.iface_value.SetValue.assert_called_once_with("https://example.com/")


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_worker_timeout_and_cancellation_release_process(self):
        for error in (TimeoutError, asyncio.CancelledError):
            worker = Mock(
                returncode=None,
                communicate=AsyncMock(side_effect=error),
                wait=AsyncMock(),
            )
            with (
                patch(
                    "chrome_windows.asyncio.create_subprocess_exec", return_value=worker
                ),
                self.assertRaises(RuntimeError if error is TimeoutError else error),
            ):
                await chrome.open_chrome_url("example.com")
            worker.kill.assert_called_once()
            worker.wait.assert_awaited_once()
