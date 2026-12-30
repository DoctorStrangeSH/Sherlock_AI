"""Desktop authorization is opt-in. Simulate the worker and never call Telegram."""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import queue
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import desktop_telegram as ui
from desktop_events import DesktopEventBus
from run_local import load_local_environment


class PasswordRequired(Exception):
    pass


class DesktopTelegramTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / ".env"
        self.events = DesktopEventBus()
        self.answers = queue.Queue()
        self.cancel = threading.Event()
        self.client = AsyncMock()
        self.client.session = Mock()
        self.client.session.save.return_value = "stub-session"
        self.client.get_me.return_value = SimpleNamespace(id=42, bot=False)

    def simulate(self, scan):
        @asynccontextmanager
        async def open_client(*_):
            yield self.client

        fake = {"telethon.errors": SimpleNamespace(SessionPasswordNeededError=PasswordRequired),
                "qrcode": Mock()}
        with patch.dict("sys.modules", fake), patch.object(ui, "connection", open_client), \
             patch.object(ui, "scan_qr", scan):
            ui.telegram_worker(self.path, (123, "a"*32, True), self.events, 1, self.answers,
                               cancel_event=self.cancel)
        return self.events.drain()

    def test_password_only_for_sign_in(self):
        self.answers.put("temporary-password")
        events = self.simulate(AsyncMock(side_effect=PasswordRequired))
        self.assertEqual(events, [("telegram", 1, "password"), ("telegram", 1, "success", 42)])
        self.client.sign_in.assert_awaited_once_with(password="temporary-password")
        values = load_local_environment(self.path, {})
        self.assertEqual(values["TELEGRAM_OWNER_ID"], "42")
        self.assertEqual(values["TELEGRAM_USE_IPV6"], "true")
        self.assertNotIn("temporary-password", self.path.read_text())
        self.client.send_code_request.assert_not_called()

    def test_cancel_during_scan_cannot_save_or_signal_success(self):
        async def scanning(*_):
            self.cancel.set()
            await asyncio.sleep(10)
        self.assertEqual(self.simulate(scanning), [])
        self.assertFalse(self.path.exists())

    def test_failed_scan_does_not_publish_exception_data(self):
        events = self.simulate(AsyncMock(side_effect=RuntimeError("tg://login?token=private")))
        self.assertEqual(events[0][2], "error")
        self.assertNotIn("private", str(events))
        self.assertFalse(self.path.exists())

    def test_file_already_exists(self):
        self.path.write_text("OLLAMA_MODEL=existing")
        scan = AsyncMock()
        self.assertEqual(self.simulate(scan)[0][2], "error")
        scan.assert_not_called()
        self.assertEqual(self.path.read_text(), "OLLAMA_MODEL=existing")
