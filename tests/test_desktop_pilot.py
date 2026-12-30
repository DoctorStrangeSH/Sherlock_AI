"""Offline behavior checks. All Telegram and Ollama responses are simulated."""
import datetime as dt
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch, Mock

from desktop_brain import analyze, fallback, PRIVATE, BrainError
from desktop_engine import Engine
from desktop_profile import Profile, erase_old
from offline_workspace import OfflineWorkspace
from telegram_pilot import ApiError

ANSWER = {"tip": "Уточни время", "handoff": False, "reply": "Какая тема встречи?",
          "items": [{"kind": "task", "text": "Уточнить время встречи", "due": "2027-01-03"}]}


class CaptureTests(unittest.TestCase):
    def test_explicit_multicapture(self):
        data = fallback("Запомни, что я люблю кофе; завтра нужно позвонить маме; заметка: книга",
                        dt.date(2026, 12, 31))
        self.assertEqual([x["kind"] for x in data["items"]], ["memory", "task", "note"])
        self.assertEqual(data["items"][1]["due"], "2027-01-01")
        self.assertEqual(fallback("Мне не нужно звонить", dt.date.today())["items"], [])

    def test_clear_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / ".env").write_text("unchanged")
            db = d / "workspace.sqlite3"
            with OfflineWorkspace(db) as w:
                w.add_task("old")
                w.add_note("old")
                w.add_memory("old")
            self.assertEqual(erase_old(d, d), 3)
            with OfflineWorkspace(db) as w:
                self.assertFalse(w.list_tasks() or w.list_notes() or w.list_memories())
            self.assertEqual((d / ".env").read_text(), "unchanged")
            with sqlite3.connect(d / "bot.db") as c:
                c.execute("CREATE TABLE unrelated(a INTEGER)")
            c.close()
            with self.assertRaises(ValueError):
                erase_old(d, d)

    def test_items_edit_delete_deduplicate(self):
        e = Engine(Profile())
        e.capture(ANSWER)
        e.capture(ANSWER)
        self.assertEqual(len(e.d["items"]), 1)
        key = e.d["items"][0]["id"]
        e.action("toggle", {"id": key})
        self.assertTrue(e.d["items"][0]["done"])
        e.action("delete", {"id": key})
        self.assertEqual(e.d["items"], [])

    def test_preview_no_writes(self):
        e = Engine(Profile())
        with patch("desktop_engine.analyze", return_value=ANSWER) as model:
            self.assertIn("встречи", e.action("preview", {"text": "Привет"})["preview"])
            self.assertIn("личного", e.action("preview", {"text": "Переведи деньги"})["preview"])
            model.assert_called_once()
        self.assertFalse(e.d["events"] or e.d["items"] or e.d["chat"])

    def test_cloud_alias_and_sensitive_data(self):
        with patch("desktop_brain.ollama", side_effect=[{"models": [{"name": "local"}]},
                   {"remote_model": "cloud", "model_info": {"foo": 1}}]) as api:
            with self.assertRaises(ValueError):
                analyze("secret", {"model": ""}, {})
            self.assertEqual(api.call_count, 2)
        self.assertTrue(PRIVATE.search("Код входа 12345"))

    def test_untrusted_output_never_becomes_action(self):
        sample = dict(ANSWER, items=[{"kind": "send", "text": "hello"},
                                    {"kind": "task", "text": "write", "due": "invalid"}])
        with patch("desktop_brain.ollama", side_effect=[{"models": [{"name": "local"}]},
                   {"model_info": {"foo": 1}}, {"message": {"content": json.dumps(sample)}}]):
            data = analyze("text", {"model": "", "tone": "warm"}, {})
        self.assertEqual(data["items"], [{"kind": "task", "text": "write", "due": ""}])


class BotTests(unittest.TestCase):
    def setUp(self):
        self.e = Engine(Profile())
        self.e.available = ["local"]
        self.p = self.e.pilot
        self.e.d["bot"] = dict(owner=11, token="hidden", cid="conn", name="name")
        self.e.action("config", {"key": "auto", "value": True})
        self.p.since = 0
        self.api = Mock()
        self.info = dict(id="conn", user={"id": 11}, rights={"can_reply": True}, is_enabled=True)
        self.api.call.return_value = self.info

    def send(self, mid=1, peer=23, text="Привет", **extra):
        msg = {"business_connection_id": "conn", "from": {"id": peer}, "chat": {"id": peer, "type": "private"},
               "date": int(time.time()), "text": text, "message_id": mid}
        self.p.ingest({"business_message": dict(msg, **extra)})
        return self.p.pending.get(str(peer))

    def test_reject_ordinary_chats_and_old_messages(self):
        self.assertIsNone(self.send(date=100))
        self.assertIsNone(self.send(sender_business_bot={"id": 1}))
        self.assertIsNone(self.send(chat={"type": "group", "id": 23}))
        self.assertIsNone(self.send(business_connection_id="stranger"))
        self.p.disconnect()
        self.assertIsNone(self.send())

    def test_pairing_not_first_come(self):
        self.p.account["owner"] = 0
        message = {"chat": {"type": "private", "id": 25}, "from": {"id": 25},
                   "text": "/start wrong", "date": time.time()}
        self.p.ingest({"message": message})
        self.assertFalse(self.p.account["owner"])
        message["text"] = "/start " + self.p.pair
        self.p.ingest({"message": message})
        self.assertEqual(self.p.account["owner"], 25)
        self.assertNotIn("hidden", json.dumps(self.e.state()))

    def test_no_model_or_pair_no_enable(self):
        self.e.available = []
        with self.assertRaises(ApiError):
            self.e.action("config", {"key": "auto", "value": True})
        self.p.disconnect()
        with self.assertRaises(ApiError):
            self.e.action("config", {"key": "auto", "value": True})

    @patch("telegram_pilot.analyze", return_value=ANSWER)
    def test_only_one_bound_reply_and_separate_memory(self, model):
        self.e.profile.record("memory", "PRIVATE")
        job = self.send()
        self.p.process(job, self.api)
        args = self.api.call.call_args
        self.assertEqual(args.args, ("sendMessage",))
        self.assertEqual(args.kwargs["chat_id"], 23)
        self.assertEqual(args.kwargs["business_connection_id"], "conn")
        self.assertEqual(ANSWER["reply"], args.kwargs["text"])
        self.assertEqual(self.e.d["items"][0]["peer"], "23")
        self.p.pending.clear()
        self.assertIsNone(self.send())
        self.p.process(self.send(peer=42), self.api)
        self.assertEqual(model.call_args.args[2], {"dialog": [], "facts": []})
        self.assertNotIn("PRIVATE", str(model.call_args_list))

    def test_deletion_invalidates_generation(self):
        job = self.send()
        self.p.ingest({"deleted_business_messages": {"business_connection_id": "conn", "chat": {"id": 23}}})
        self.assertFalse(self.p.valid(job))

    @patch("telegram_pilot.analyze", return_value=ANSWER)
    def test_owner_cancels_only_same_turn(self, model):
        job = self.send()
        self.send(mid=2, **{"from": {"id": 11}})
        self.assertFalse(self.p.valid(job))
        next_job = self.send(mid=3)
        self.send(mid=2, **{"from": {"id": 11}})
        self.p.process(next_job, self.api)
        model.assert_called_once()
        self.assertEqual(self.api.call.call_args.args, ("sendMessage",))

    def test_pause_during_generation(self):
        def pause(*args, **kwargs):
            self.e.action("config", {"key": "auto", "value": False})
            return ANSWER
        with patch("telegram_pilot.analyze", side_effect=pause):
            self.p.process(self.send(), self.api)
        self.assertTrue(all(c.args[0] != "sendMessage" for c in self.api.call.call_args_list))
        self.assertFalse(self.e.d["items"])

    @patch("telegram_pilot.analyze", return_value=ANSWER)
    def test_mismatch_and_revocation(self, model):
        self.api.call.side_effect = [dict(self.info, user={"id": 12}), self.info, dict(self.info, rights={})]
        self.p.process(self.send(), self.api)
        model.assert_not_called()
        self.p.process(self.send(mid=2), self.api)
        self.assertFalse(self.e.d["items"])

    @patch("telegram_pilot.analyze")
    def test_private_handoff_only_neutral_ack(self, model):
        self.p.process(self.send(text="Пароль 12345"), self.api)
        model.assert_not_called()
        self.assertEqual([c.args[0] for c in self.api.call.call_args_list],
                         ["getBusinessConnection", "getBusinessConnection", "sendMessage"])
        self.assertIn("личного", self.api.call.call_args.kwargs["text"])
        self.assertNotIn("12345", str(self.api.call.call_args_list))
        self.assertTrue(self.p.valid(self.send(mid=2)))
        self.assertNotIn("12345", json.dumps(self.e.state()))

    def test_existing_timers_removed_without_changing_config(self):
        self.e.d["pause"] = {"23": time.time() + 1800}
        new = Engine(self.e.profile)
        self.assertNotIn("pause", new.d)
        self.assertTrue(new.d["config"]["auto"])
        self.assertEqual(new.pilot.account["cid"], "conn")

    @patch("telegram_pilot.analyze", return_value=ANSWER)
    def test_long_dialog_no_cooldown_or_duplicate(self, model):
        for mid in range(1, 13):
            job = self.send(mid)
            self.p.process(job, self.api)
            self.p.process(job, self.api)
        self.assertEqual(sum(c.args[0] == "sendMessage" for c in self.api.call.call_args_list), 12)
        self.assertEqual(model.call_count, 12)

    @patch("telegram_pilot.analyze", side_effect=[BrainError("Генерация · HTTP 503"), ANSWER])
    def test_model_failure_ack_then_recovers(self, model):
        self.p.process(self.send(text="Что нового?"), self.api)
        self.assertIn("подробно", self.api.call.call_args.kwargs["text"])
        self.assertNotIn("503", self.api.call.call_args.kwargs["text"])
        self.assertIn("Ollama · Генерация · HTTP 503", str(self.e.d["events"]))
        self.assertFalse(self.e.d["items"])
        self.p.process(self.send(mid=2), self.api)
        self.assertIn(ANSWER["reply"], self.api.call.call_args.kwargs["text"])

    @patch("telegram_pilot.analyze", return_value=ANSWER)
    def test_ambiguous_send_not_repeated_and_logs_scrubbed(self, model):
        self.api.call.side_effect = [TimeoutError(), self.info, self.info, TimeoutError("hidden")]
        job = self.send()
        self.p.process(job, self.api)
        self.p.process(job, self.api)
        self.assertEqual([c.args[0] for c in self.api.call.call_args_list],
                         ["getBusinessConnection"] * 3 + ["sendMessage"])
        self.assertIn("Отправка Telegram", str(self.e.d["events"]))
        self.assertNotIn("hidden", str(self.e.d["events"]))

    @patch("desktop_engine.analyze", return_value=ANSWER)
    def test_read_only_probe(self, model):
        self.p.account["token"] = "123456:" + "a" * 36
        self.e.profile.record("memory", "PRIVATE")
        before = json.dumps(self.e.d)
        with patch("telegram_pilot.Bot.call", return_value=self.info) as call:
            out = self.e.action("diagnose", {})
            call.assert_called_once_with("getBusinessConnection", business_connection_id="conn")
        self.assertEqual([c["ok"] for c in out["checks"]], [True, True])
        self.assertNotIn("PRIVATE", str(model.call_args))
        self.assertEqual(json.dumps(self.e.d), before)
        model.side_effect = RuntimeError("secret")
        with patch("telegram_pilot.Bot.call", return_value=dict(self.info, rights={})):
            out = self.e.action("diagnose", {})
        self.assertEqual([c["ok"] for c in out["checks"]], [False, False])
        self.assertNotIn("secret", str(out))
        self.assertNotIn(self.p.account["token"], str(out))


class OllamaTests(unittest.TestCase):
    def test_qwen_compatibility_and_unconfirmed_meeting(self):
        reply = dict(ANSWER, reply="Привет! Давай завтра? 😊",
                     items=[dict(kind="task", text="Встреча завтра", due="2027-01-03")])
        for failure in (BrainError("bad request", status=400), {"message": {"content": "not JSON"}}):
            with patch("desktop_brain.ollama", side_effect=[
                {"models": [{"name": "qwen3:8b"}]}, {"model_info": {"foo": 1}, "capabilities": ["thinking"]},
                failure, {"message": {"content": "```json\n" + json.dumps(reply) + "\n```"}}
            ]) as api:
                ans = analyze("Привет! Как насчёт встречи завтра?", {"model": "", "tone": "warm"}, {}, True)
                self.assertIs(api.call_args_list[2].args[1]["think"], False)
                self.assertEqual(api.call_args.args[1]["format"], "json")
                self.assertEqual(ans["items"], [dict(kind="task", text="Уточнить время встречи", due="")])
                self.assertNotIn("Давай", ans["reply"])

    def test_bad_output_cannot_become_auto_reply(self):
        bad = {"message": {"content": "unexpected text"}}
        with patch("desktop_brain.ollama", side_effect=[
                {"models": [{"name": "test"}]}, {"model_info": {"foo": 1}}, bad, bad]):
            with self.assertRaises(BrainError):
                analyze("Привет", {"model": "", "tone": "warm"}, {}, True)
