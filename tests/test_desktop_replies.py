"""Offline checks for turn handling, opt-in and signature-free generation."""
import json
import threading
import time
import unittest
from unittest.mock import Mock, patch

from desktop_brain import analyze, resolve_reply, PRIVATE
from desktop_engine import Engine
from desktop_openai import CloudError
from desktop_profile import Profile
from desktop_replies import echoes, turn
from telegram_pilot import ApiError

KEY = "sk-" + "x" * 40
INFO = dict(id="c", user={"id": 11}, rights={"can_reply": True}, is_enabled=True)


def answer(text):
    return dict(reply=text, tip="", items=[], handoff=False)


class ReplyTests(unittest.TestCase):
    def setUp(self):
        self.e = Engine(Profile())
        self.p = self.e.pilot
        self.e.d["bot"] = dict(owner=11, token="123456:" + "x" * 35, cid="c", linked=True)
        self.e.d["config"]["auto"] = True
        self.p.since = 0

    def send(self, text, mid, peer=23, owner=False):
        msg = {"business_connection_id": "c", "from": {"id": 11 if owner else peer},
               "chat": {"id": peer, "type": "private"}, "date": int(time.time()),
               "text": text, "message_id": mid}
        self.p.ingest({"business_message": msg})
        return self.p.pending.get(str(peer))

    def test_echo_detector(self):
        self.assertTrue(echoes("А когда ты вернёшься домой?", "Домой ты когда вернешься?"))
        self.assertTrue(echoes("Привет!\nКак дела?", "Дела как?"))
        self.assertFalse(echoes("Ну как дела?", "Привет! А что у тебя нового?"))
        self.assertFalse(echoes("Тебе чай или кофе?", "Чай"))
        self.assertFalse(echoes("Привет", "Привет :)"))
        self.assertTrue(echoes("Вроде да", "А ты как думаешь?", [turn("автоответ", "а ты как думаешь?")]))

    def test_echo_rewritten_before_delivery(self):
        incoming = "Хочу летом в Японию"
        with patch("desktop_brain.ollama", side_effect=[
            {"models": [{"name": "qwen3:8b"}]}, {"model_info": {"foo": 1}},
            {"message": {"content": json.dumps(answer("В Японию летом хочу!"))}},
            {"message": {"content": json.dumps(answer("Sherlock · ИИ-помощник\nС Токио начнёшь? :)"))}}
        ]) as local:
            api = Mock()
            api.call.return_value = INFO
            self.p.process(self.send(incoming, 1), api)
            self.assertEqual(local.call_count, 4)
            self.assertEqual(local.call_args.args[1]["keep_alive"], "15m")
            self.assertEqual(sum(c.args[0] == "sendMessage" for c in api.call.call_args_list), 1)
            self.assertEqual(api.call.call_args.kwargs["text"], "С Токио начнёшь? :)")
            self.assertIn(" с\n", self.e.d["events"][0]["text"])

    def test_two_echoes_no_third_call(self):
        with patch("desktop_brain.complete", return_value=json.dumps(answer("Завтра во сколько?"))) as api:
            result = analyze("Во сколько завтра?", {"provider": "openai", "api_key": KEY}, {}, True)
            reply, why = resolve_reply("Во сколько завтра?", result)
            self.assertTrue(why)
            self.assertNotIn("завтра", reply.lower())
            self.assertEqual(api.call_count, 2)

    def test_owner_turn_ram_only(self):
        self.send("Какой фильм?", 1)
        self.send("Давай детектив", 2, owner=True)
        self.assertEqual(self.p.history["23"], [turn("собеседник", "Какой фильм?"),
                                                turn("я", "Давай детектив")])
        self.assertNotIn("детектив", json.dumps(self.e.d, ensure_ascii=False))
        self.send("код входа 12345", 3, owner=True)
        self.assertNotIn("23", self.p.history)

    def test_cloud_opt_in_and_removal(self):
        self.assertTrue(PRIVATE.search(KEY))
        self.send("Только локально", 1, owner=True)
        with patch("desktop_brain.complete", return_value=json.dumps(answer("Привет! Как ты?"))) as api:
            with self.assertRaises(ApiError):
                self.e.action("config", {"key": "provider", "value": "openai"})
            api.assert_not_called()
            state = self.e.action("provider", {"key": KEY, "provider": "openai"})
            self.assertFalse(self.p.history)
            self.assertNotIn(KEY, json.dumps(state))
            self.assertNotIn("Только локально", str(api.call_args))
            self.e.profile.record("memory", "PRIVATE_FACT", peer="23")
            self.p.since = 0  # simulate a fresh turn after changing providers
            fake = Mock()
            fake.call.return_value = INFO
            self.p.process(self.send("Что нового?", 2), fake)
            self.assertNotIn("PRIVATE_FACT", str(api.call_args))
            self.assertNotIn(KEY, str(api.call_args.args[1]))
            self.assertEqual(api.call_count, 2)
            self.e.action("provider", {"provider": "ollama"})
            self.assertFalse(self.p.history)
            self.assertNotIn(KEY, str(self.e.d))
            self.assertTrue(self.e.d["config"]["auto"])

    def test_failed_probe_keeps_local(self):
        with patch("desktop_brain.complete", side_effect=CloudError("HTTP 401")):
            with self.assertRaisesRegex(ApiError, "401"):
                self.e.action("provider", {"key": KEY, "provider": "openai"})
        self.assertNotIn(KEY, str(self.e.d))
        self.assertEqual(self.e.d["config"]["provider"], "ollama")

    @patch("desktop_openai.http.client.HTTPSConnection")
    def test_openai_protocol_and_private_chat_isolation(self, connection):
        cfg = {"provider": "openai", "api_key": KEY, "model": "", "tone": "warm"}
        res = connection.return_value.getresponse.return_value
        res.status = 200
        res.read.return_value = json.dumps({"choices": [{"finish_reason": "stop",
            "message": {"content": json.dumps(answer("Поздравляю!"))}}]}).encode()
        with patch("desktop_brain.ollama", side_effect=ConnectionError):
            with self.assertRaises(ConnectionError):
                analyze("personal", cfg, {})
            connection.assert_not_called()
            analyze("Сдал экзамен", cfg, {"facts": ["NOT_FOR_API"]}, True)
        args = connection.return_value.request.call_args.args
        self.assertEqual(args[1], "/v1/chat/completions")
        self.assertEqual(args[3]["Authorization"], "Bearer " + KEY)
        body = json.loads(args[2])
        self.assertFalse(body["store"])
        self.assertNotIn("NOT_FOR_API", str(body))
        self.assertNotIn(KEY, str(body))
        self.assertTrue(body["response_format"]["json_schema"]["strict"])
        res.status = 429
        with self.assertRaisesRegex(CloudError, "429"):
            analyze("Сдал экзамен", cfg, {}, True)

    def test_two_peers_in_parallel_one_send_each(self):
        self.send("Первый вопрос", 1)
        self.send("Второй вопрос", 2, peer=42)
        barrier = threading.Barrier(2)
        seen = []
        sent = []
        done = threading.Event()

        def run(text, *args, **kwargs):
            seen.append(text)
            barrier.wait(timeout=3)
            return answer("А какие есть варианты?")

        def bot(method, **args):
            if method == "sendMessage":
                sent.append(args["chat_id"])
                if len(sent) == 2:
                    done.set()
            return INFO

        with patch("telegram_pilot.analyze", side_effect=run), patch("telegram_pilot.Bot.call", side_effect=bot):
            workers = [threading.Thread(target=self.p.work, daemon=True) for _ in range(2)]
            for worker in workers:
                worker.start()
            try:
                self.assertTrue(done.wait(6))
            finally:
                self.e.stop.set()
                for worker in workers:
                    worker.join(2)
        self.assertCountEqual(seen, ["Первый вопрос", "Второй вопрос"])
        self.assertCountEqual(sent, [23, 42])
        self.assertFalse(self.p.active)
