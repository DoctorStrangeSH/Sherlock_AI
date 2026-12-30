"""Simulate delivery, expiry and account checks without credentials or network."""
import asyncio
from contextlib import redirect_stdout
from io import StringIO
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import telegram_login as login
import telegram_setup as cli


def delivery(key, timeout=0, fallback=True):
    return SimpleNamespace(
        type=type("SentCodeTypeApp", (), {})(),
        next_type=type("CodeTypeSms", (), {})() if fallback else None,
        timeout=timeout, phone_code_hash=key,
    )


class TelegramLoginFlowTests(unittest.IsolatedAsyncioTestCase):
    def test_delivery_helpers_show_fallback_without_exposing_hash(self):
        sent = delivery("must-not-be-printed", 75)
        self.assertIn("служебный чат Telegram", cli.delivery_hint(sent))
        self.assertEqual(cli.next_delivery_hint(sent), "SMS")
        self.assertEqual(cli.delivery_timeout(sent), 75)
        self.assertNotIn(sent.phone_code_hash, cli.delivery_hint(sent))

    async def test_resend_uses_new_hash_and_waits_only_remaining_time(self):
        client = AsyncMock()
        first = delivery("old", 75)
        client.send_code_request.return_value = first
        events = []

        async def resend(*args):
            events.append("resend")
            return delivery("new")

        async def wait(seconds):
            events.append(seconds)

        with redirect_stdout(StringIO()) as output, patch.object(cli, "getpass", side_effect=["r", "12345"]), \
             patch.object(cli, "time", monotonic=Mock(side_effect=[10, 52, 86])), \
             patch.object(cli, "request_alternative_code", side_effect=resend) as retry, \
             patch.object(cli.asyncio, "sleep", side_effect=wait):
            await cli.authorize_phone(client, "+123")
        self.assertIn("осталось 33 сек.", output.getvalue())
        self.assertNotIn("12345", output.getvalue())
        self.assertNotIn(first.phone_code_hash, output.getvalue())
        retry.assert_awaited_once_with(client, "+123", first)
        self.assertEqual(events, [33, "resend"])
        client.sign_in.assert_awaited_once_with(phone="+123", code="12345", phone_code_hash="new")

    async def test_missing_code_switches_to_qr_without_resend(self):
        client = AsyncMock()
        client.send_code_request.return_value = delivery("old", fallback=False)
        with redirect_stdout(StringIO()) as output, patch.object(cli, "getpass", return_value="q"), \
             patch.object(cli, "scan_qr") as scan, patch.object(cli, "request_alternative_code") as retry:
            await cli.authorize_phone(client, "+123")
        self.assertIn("Повторная отправка недоступна", output.getvalue())
        self.assertNotIn("R —", output.getvalue())
        retry.assert_not_awaited()
        scan.assert_awaited_once_with(client, cli.show_qr)
        client.sign_in.assert_not_called()

    async def test_no_fallback_without_telegram_permission(self):
        with self.assertRaises(RuntimeError):
            await cli.request_alternative_code(AsyncMock(), "+123", delivery("secret", fallback=False))

    async def test_qr_listener_precedes_display_and_refreshes_on_expiry(self):
        log = []
        client = AsyncMock()
        first = SimpleNamespace(url="first")
        second = SimpleNamespace(url="second")

        async def qr():
            token = second if log else first
            token.expires = datetime.now(timezone.utc) + timedelta(seconds=30)

            async def wait():
                log.append("listening")
                await asyncio.sleep(0)
                if token is first:
                    token.expires = datetime.now(timezone.utc)
                    raise asyncio.TimeoutError
            token.wait = wait
            return token

        client.qr_login.side_effect = qr
        await login.scan_qr(client, lambda url, deadline: log.append(url))
        self.assertEqual(log, ["listening", "first", "listening", "second"])
        client.send_code_request.assert_not_called()

    async def test_qr_refresh_is_bounded(self):
        token = SimpleNamespace(url="qr", expires=None)
        async def wait():
            await asyncio.sleep(0)
            token.expires = datetime.now(timezone.utc)
            raise asyncio.TimeoutError
        token.wait = wait
        client = AsyncMock()
        token.expires = datetime.now(timezone.utc) + timedelta(seconds=30)
        client.qr_login.return_value = token
        with self.assertRaises(login.LoginProblem):
            await login.scan_qr(client, Mock(), attempts=1)
        client.qr_login.assert_awaited_once()

    async def test_reject_bot_and_wrong_owner(self):
        client = AsyncMock()
        for bot, owner in ((True, 123), (False, 999)):
            client.get_me.return_value = SimpleNamespace(id=123, bot=bot)
            with self.assertRaises(login.LoginProblem):
                await login.verify_account(client, owner)

    async def test_session_check_cannot_trigger_implicit_login(self):
        client = AsyncMock()
        client.is_user_authorized.return_value = False
        with patch.dict("sys.modules", {
            "telethon": SimpleNamespace(TelegramClient=Mock(return_value=client)),
            "telethon.sessions": SimpleNamespace(StringSession=Mock()),
        }):
            with self.assertRaises(login.LoginProblem):
                await login.check_saved(dict(TELEGRAM_API_ID="42", TELEGRAM_API_HASH="a"*32,
                                             TELEGRAM_SESSION_STRING="placeholder", TELEGRAM_OWNER_ID="1"))
        client.connect.assert_awaited_once()
        client.disconnect.assert_awaited_once()
        client.__aenter__.assert_not_called()
        client.start.assert_not_called()
        client.send_code_request.assert_not_called()

    async def test_connect_failure_disconnects(self):
        client = AsyncMock()
        client.connect.side_effect = OSError
        with patch.dict("sys.modules", {
            "telethon": SimpleNamespace(TelegramClient=Mock(return_value=client)),
            "telethon.sessions": SimpleNamespace(StringSession=Mock()),
        }):
            with self.assertRaises(OSError):
                async with login.connection(42, "a"*32, {}):
                    self.fail("Failed to connect")
        client.disconnect.assert_awaited_once()
