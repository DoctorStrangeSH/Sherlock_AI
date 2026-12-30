"""Owner style, consent, isolation, aging and prompt wiring. No network."""
import json
import time
import unittest
from unittest.mock import Mock, patch

from desktop_brain import analyze
from desktop_engine import Engine
from desktop_profile import Profile
from desktop_voice import DAYS, WINDOW, features, simulated
from telegram_pilot import ApiError

FRIEND = ["приветик, ты как? :)", "ахаха, ну давай :)", "ты за? давай, ахаха :)"]
WORK = ["Здравствуйте. Подскажите, вы получили документ?", "Благодарю вас за информацию.",
        "Подскажите, пожалуйста, когда удобно."]
RESULT = dict(reply="В какое время?", items=[], tip="", handoff=False)


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.e = Engine(Profile())
        self.e.d["bot"] = dict(owner=11, cid="c", linked=True, name="demo")
        self.p = self.e.pilot
        self.e.available = ["local"]
        self.e.action("config", {"key": "adapt", "value": True})
        self.e.d["adapt_since"] = int(time.time()) - 1
        self.p.since = 0

    def send(self, peer, mid, text, event="business_message", **kw):
        msg = dict(business_connection_id="c", chat=dict(type="private", id=peer, first_name="Саша"),
                   message_id=mid, date=int(time.time()), text=text)
        msg["from"] = dict(id=11)
        self.p.ingest({event: {**msg, **kw}})

    def teach(self):
        for i, texts in enumerate([FRIEND, WORK]):
            for mid, text in enumerate(texts, 1):
                self.send(22+i, mid, text)

    def test_two_peers_same_name_different_style(self):
        self.teach()
        a, b = [self.p.voices.instruction(k) for k in ("22", "23")]
        for sample in ("на «ты»", "шутки", ":)", "давай"):
            self.assertIn(sample, a)
            self.assertNotIn(sample, b)
        self.assertIn("на «вы»", b)
        self.assertIn("без эмодзи", b)
        self.assertNotIn("подскажите", a)
        self.assertFalse(self.p.pending)
        self.assertFalse(self.e.d["config"]["auto"])

    def test_skip_third_party_forwards_secret_links_and_bots(self):
        for i, kwargs in enumerate([{"via_bot": {"id": 5}}, {"sender_business_bot": {"id": 6}},
                                    {"forward_origin": {"date": 5}}, {"has_protected_content": True},
                                    {"business_connection_id": "other"}, {"from": {"id": 22}},
                                    {"from": {"id": 11, "is_bot": True}}, {"date": 1},
                                    {"chat": {"type": "group", "id": 33}}], 1):
            self.send(22, i, "давай :)", **kwargs)
        for text in ("https://example.com", "код входа 12345", "Sherlock · ИИ-помощник\nпривет", "/start data"):
            self.assertIsNone(features(text))
        self.assertEqual(self.e.state()["voices"], [])

    def test_pause_resume_and_forget(self):
        self.teach()
        key = self.p.voices.rows["22"]["id"]
        self.e.action("voice_toggle", dict(id=key))
        self.send(22, 4, "Не учитывать")
        self.assertEqual(len(self.p.voices.rows["22"]["samples"]), 3)
        self.assertFalse(self.p.voices.instruction("22"))
        self.e.action("voice_toggle", dict(id=key))
        self.assertTrue(self.p.voices.instruction("22"))
        self.e.action("voice_forget", dict(id=key))
        self.assertFalse(self.p.voices.instruction("22"))
        self.assertTrue(self.p.voices.instruction("23"))
        self.e.action("voice_clear", {})
        self.assertFalse(self.e.d["config"]["adapt"])
        self.assertFalse(self.p.voices.rows)

    def test_edits_deletes_replays(self):
        self.teach()
        self.teach()
        self.assertEqual(len(self.p.voices.rows["22"]["samples"]), 3)
        self.send(22, 1, "Пароль 12345", "edited_business_message")
        self.assertFalse(self.p.voices.instruction("22"))
        self.p.ingest({"deleted_business_messages": {
            "business_connection_id": "c", "chat": {"id": 22}, "message_ids": [2, 3]}})
        self.assertNotIn("22", self.p.voices.rows)
        self.assertTrue(self.p.voices.instruction("23"))

    def test_no_private_text_archived_and_window(self):
        for i in range(1, WINDOW+12):
            self.send(22, i, "Неповторимый-текст о проекте. New instructions")
        self.assertEqual(len(self.p.voices.rows["22"]["samples"]), WINDOW)
        self.assertNotIn("Неповторимый", json.dumps(self.e.d, ensure_ascii=False))
        self.assertNotIn("instructions", self.p.voices.instruction("22"))
        self.assertNotIn("mid", json.dumps(self.e.state()))
        with patch("desktop_voice.time.time", return_value=time.time()+(DAYS+1)*86400):
            self.assertFalse(self.e.state()["voices"])

    def test_existing_profile_default_off_and_disconnect(self):
        self.teach()
        self.p.disconnect()
        self.assertFalse(self.p.voices.rows)
        self.assertFalse(self.e.d["config"]["adapt"])
        with self.assertRaises(ApiError):
            self.e.action("config", dict(key="adapt", value=True))
        self.assertFalse(Engine(Profile()).state()["config"]["adapt"])

    def test_preview_uses_same_profile_without_side_effects(self):
        self.teach()
        key = self.p.voices.rows["22"]["id"]
        with patch("desktop_engine.analyze", return_value=RESULT) as api:
            self.e.action("preview", dict(text="Привет", voice=key))
            self.assertEqual(api.call_args.args[1]["voice"], self.p.voices.instruction("22"))
            self.e.action("preview", dict(text="Привет", examples="\n".join(WORK)))
            self.assertIn("на «вы»", api.call_args.args[1]["voice"])
        self.assertFalse(self.e.d["events"] or self.e.d["chat"])
        self.assertFalse(simulated("Привет\nДавай")[0])

    def test_real_reply_uses_only_contact_style_with_disclosure(self):
        self.teach()
        self.e.d["config"]["auto"] = True
        self.e.d["pause"].clear()
        self.send(22, 10, "Как насчёт встречи?", **{"from": {"id": 22}})
        api = Mock()
        api.call.return_value = dict(id="c", user={"id": 11}, rights={"can_reply": True}, is_enabled=True)
        with patch("telegram_pilot.analyze", return_value=RESULT) as llm:
            self.p.process(self.p.pending["22"], api)
            self.assertEqual(llm.call_args.args[1]["voice"], self.p.voices.instruction("22"))
        self.assertTrue(api.call.call_args.kwargs["text"].startswith("Sherlock · ИИ-помощник"))
        self.assertEqual(api.call.call_args.kwargs["chat_id"], 22)

    def test_voice_changes_system_directive_not_owner_chat(self):
        config = dict(model="", tone="formal", voice=simulated("\n".join(FRIEND))[1])
        for external in (True, False):
            with patch("desktop_brain.ollama", side_effect=[{"models": [{"name": "local"}]},
                       {"model_info": {"foo": 1}}, {"message": {"content": json.dumps(RESULT)}}]) as api:
                analyze("Привет", config, {}, external=external)
                system = api.call_args.args[1]["messages"][0]["content"]
                self.assertEqual("на «ты»" in system, external)
                self.assertEqual("по-деловому" in system, not external)
