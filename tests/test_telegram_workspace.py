"""Offline checks for the verified desktop Telegram workspace."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from importlib.util import find_spec
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import telegram_workspace as tg
import telegram_writing as writing
from draft_queue import TTL_SECONDS


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.book = tg.Workspace(1, clock=lambda: self.now)
        self.person = tg.Person(2, "Контакт", "contact", 123)

    def test_expiry_not_extended_by_edit(self):
        self.book.write(1, "original")
        self.now += TTL_SECONDS - 1
        updated = self.book.write(1, "edit")
        self.now += 1
        self.assertIsNone(self.book.draft(1))
        with self.assertRaises(tg.LoginProblem):
            self.book.confirm(1, updated)

    def test_preview_must_match_text_and_contact_and_is_single_use(self):
        self.book.allow(self.person)
        old = self.book.write(2, "hello")
        new = self.book.write(2, "updated")
        with self.assertRaises(tg.LoginProblem):
            self.book.confirm(2, old)
        with self.assertRaises(tg.LoginProblem):
            self.book.confirm(1, new)
        self.assertEqual(self.book.confirm(2, new), (self.person, new))
        with self.assertRaises(tg.LoginProblem):
            self.book.confirm(2, new)

    def test_revoke_only_affects_one_contact(self):
        with self.assertRaises(tg.LoginProblem):
            self.book.write(2, "hello")
        self.book.allow(self.person)
        saved = self.book.write(1, "me")
        old = self.book.write(2, "hello")
        self.book.revoke(2)
        self.book.allow(self.person)
        self.assertIsNone(self.book.draft(2))
        with self.assertRaises(tg.LoginProblem):
            self.book.confirm(2, old)
        self.assertEqual(self.book.draft(1), saved)

    def test_exclude_unsupported_accounts(self):
        for flag in ("bot", "deleted", "support", "scam", "fake", "min"):
            with self.assertRaises(tg.LoginProblem):
                tg.person(SimpleNamespace(id=2, access_hash=42, **{flag: True}), 1)
        with self.assertRaises(tg.LoginProblem):
            tg.person(SimpleNamespace(id=777000, access_hash=42), 1)
        for value in ("+123456789", "https://t.me/person", "123", "me", "@@demo"):
            with self.assertRaises(tg.LoginProblem):
                tg.username(value)

    def test_owner_change_blocks_even_contact_lookup(self):
        client = AsyncMock()
        client.get_me.return_value = SimpleNamespace(id=22, bot=False)

        @asynccontextmanager
        async def open_client(*_):
            yield client

        env = dict(TELEGRAM_OWNER_ID="1", TELEGRAM_SESSION_STRING="stub",
                   TELEGRAM_API_ID="123", TELEGRAM_API_HASH="stub")
        with patch.object(tg, "connection", open_client), patch.object(
                tg, "load_local_environment", return_value=env), patch.object(tg, "perform") as call:
            with self.assertRaises(tg.LoginProblem):
                asyncio.run(tg.request(None, 1, "contacts", None))
            call.assert_not_called()

    def test_unknown_delivery_does_not_retry_or_echo_exception(self):
        events = Mock()
        with patch.object(tg, "request", side_effect=TimeoutError("secret")) as request:
            tg.network_worker(None, 1, "send", None, events, 3, cancel_event=Event())
        request.assert_awaited_once()
        events.publish.assert_called_once()
        self.assertIn("Проверь чат", events.publish.call_args.args[-1])
        self.assertNotIn("secret", str(events.publish.call_args))


@unittest.skipUnless(find_spec("telethon"), "Telethon is installed in Windows preview CI")
class TransportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from telethon.tl import types
        self.types = types
        self.client = AsyncMock()
        self.user = types.User(id=2, first_name="Имя", username="somebody", contact=True, access_hash=42)
        self.client.get_entity.return_value = self.user
        self.client.send_message.return_value = SimpleNamespace(id=7)
        self.target = tg.person(self.user, 1)
        self.book = tg.Workspace(1)
        self.book.allow(self.target)

    async def test_contacts_dont_read_messages(self):
        self.client.return_value = SimpleNamespace(users=[
            self.user, self.types.User(id=3, bot=True, contact=True, access_hash=12)])
        self.assertEqual(await tg.perform(self.client, 1, "contacts", None), [self.target])
        self.assertEqual(await tg.perform(self.client, 1, "lookup", "somebody"), self.target)
        self.client.get_entity.assert_awaited_once_with("@somebody")
        self.client.get_messages.assert_not_called()
        self.client.send_read_acknowledge.assert_not_called()

    async def test_history_is_limited_and_read_receipt_bound(self):
        def message(i, **kw):
            return SimpleNamespace(id=i, is_private=True, chat_id=2, out=False,
                                   date=datetime.now(timezone.utc), message=str(i), **kw)
        self.client.get_messages.return_value = [
            message(8), message(7, ttl_period=20), message(6, noforwards=True),
            message(5, media=SimpleNamespace(ttl_seconds=10)), message(4)]
        lines = await tg.perform(self.client, 1, "history", (self.target, None))
        self.assertEqual([row[1] for row in lines], ["4", "8"])
        self.assertEqual(self.client.get_messages.call_args.kwargs, {"limit": 5})
        self.assertEqual(self.client.send_read_acknowledge.call_args.kwargs, {"max_id": 8})
        self.client.send_message.assert_not_called()

    async def test_self_target_uses_saved_messages(self):
        data = self.book.confirm(1, self.book.write(1, "**text**"))
        self.assertEqual(await tg.perform(self.client, 1, "send", data), 7)
        self.client.send_message.assert_awaited_once_with(
            self.types.InputPeerSelf(), "**text**", parse_mode=None, link_preview=False)
        self.client.get_messages.assert_not_called()

    async def test_only_confirmed_numeric_peer(self):
        data = self.book.confirm(2, self.book.write(2, "draft"))
        with self.assertRaises(tg.LoginProblem):
            await tg.perform(self.client, 1, "send", (self.book.people[1], data[1]))
        self.client.send_message.assert_not_called()
        await tg.perform(self.client, 1, "send", data)
        self.client.send_message.assert_awaited_once_with(
            self.types.InputPeerUser(2, 42), "draft", parse_mode=None, link_preview=False)

    async def test_contact_changed_since_preview(self):
        data = self.book.confirm(2, self.book.write(2, "hello"))
        self.user.username = "new_name"
        with self.assertRaises(tg.LoginProblem):
            await tg.perform(self.client, 1, "send", data)
        self.client.send_message.assert_not_called()


class LocalWritingTests(unittest.TestCase):
    def test_remote_endpoint_rejected_before_connection(self):
        with patch.object(writing, "OLLAMA_URL", "https://example.org"), self.assertRaises(tg.LoginProblem):
            writing.post("/api/show", {})

    def test_remote_model_rejected_before_sending_text(self):
        with patch.object(writing, "post", return_value={"remote_host": "remote"}) as call:
            with self.assertRaises(tg.LoginProblem):
                writing.rewrite("my text", "alias", "warm", Event())
            call.assert_called_once_with("/api/show", {"model": "alias"})

    def test_only_manual_draft_in_user_prompt(self):
        with patch.object(writing, "post", side_effect=[
                {"model_info": {"arch": "x"}}, {"message": {"content": "result"}}]) as call:
            self.assertEqual(writing.rewrite("my text", "local", "warm", Event()), "result")
            messages = call.call_args.args[1]["messages"]
            self.assertEqual(len(messages), 2)
            self.assertEqual(messages[-1], {"role": "user", "content": "my text"})
