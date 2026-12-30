"""Private Telegram Bot API worker. Uses a dedicated bot, never a personal session."""
import collections
import http.client
import json
import re
import math
import secrets
import threading
import time

from desktop_brain import PRIVATE, HANDOFF, analyze
from desktop_voice import Voices


class ApiError(Exception):
    pass


class Bot:
    def __init__(self, token):
        if not re.fullmatch(r"[0-9]{5,16}:[a-zA-Z0-9_-]{26,80}", token):
            raise ApiError("Проверь токен из BotFather.")
        self.token = token

    def call(self, method, **args):
        conn = http.client.HTTPSConnection("api.telegram.org", timeout=17)
        try:
            conn.request("POST", f"/bot{self.token}/{method}", json.dumps(args).encode(),
                         {"Content-Type": "application/json"})
            res = conn.getresponse()
            result = json.loads(res.read(8_000_000))
            if not result.get("ok"):
                raise ApiError({401: "Токен недействителен.", 409: "Бот уже занят другим приложением.",
                                429: "Telegram просит сделать паузу."}.get(res.status, "Telegram отклонил запрос."))
            return result["result"]
        finally:
            conn.close()


def linked(info, owner):
    return bool(owner and info.get("user", {}).get("id") == owner and info.get("is_enabled")
                and (info.get("rights") or {}).get("can_reply"))


class Pilot:
    def __init__(self, engine):
        self.engine = engine
        self.p = engine.profile
        self.voices = Voices(self.p.data)
        self.stop = engine.stop
        self.generation = 0
        self.pending = {}
        self.history = {}
        self.recent = collections.defaultdict(collections.deque)
        self.status = ""
        self.since = math.ceil(time.time())
        self.pair = secrets.token_urlsafe(18)
        self.wake = threading.Event()
        self.running = False

    @property
    def account(self):
        return self.p.data["bot"]

    def connect(self, token):
        bot = Bot(token.strip())
        me = bot.call("getMe")
        if not me.get("can_connect_to_business"):
            raise ApiError("Включи Secretary Mode для бота в BotFather.")
        if bot.call("getWebhookInfo").get("url"):
            raise ApiError("Этот бот использует webhook. Создай отдельного бота для Sherlock.")
        with self.p.lock:
            if self.account:
                raise ApiError("Сначала отключи прежнего бота.")
            self.p.data["bot"] = dict(token=bot.token, name=me["username"], owner=0, offset=0)
            self.pair = secrets.token_urlsafe(18)
            self.status = "Подтверди свой аккаунт"
            self.p.save()
            self.wake.set()

    def cancel(self):
        self.pending.clear()
        self.history.clear()
        self.generation += 1
        self.since = math.ceil(time.time())

    def disconnect(self):
        with self.p.lock:
            self.cancel()
            self.p.data["config"]["auto"] = False
            self.p.data["config"]["adapt"] = False
            self.voices.rows.clear()
            self.p.data["bot"] = {}
            self.p.data["pause"] = {}
            self.status = ""
            self.p.save()
            self.wake.set()

    def start(self):
        for fn in (self.poll, self.work):
            threading.Thread(target=fn, daemon=True).start()

    def poll(self):
        while not self.stop.is_set():
            with self.p.lock:
                acc = self.account
            if not acc:
                self.wake.wait(2)
                self.wake.clear()
                continue
            try:
                api = Bot(acc["token"])
                updates = api.call("getUpdates", offset=acc["offset"], timeout=7, limit=30,
                                   allowed_updates=["message", "business_connection", "business_message",
                                                    "edited_business_message", "deleted_business_messages"])
                # A bot paired after Telegram's connection update can receive the
                # owner's outgoing messages before its first inbound message.
                recovered = None
                if acc["owner"] and not acc.get("cid") and self.p.data["config"]["adapt"]:
                    for update in updates:
                        msg = update.get("business_message") or {}
                        cid = msg.get("business_connection_id")
                        if cid and (msg.get("from") or {}).get("id") == acc["owner"]:
                            info = api.call("getBusinessConnection", business_connection_id=cid)
                            if info.get("id") == cid and linked(info, acc["owner"]):
                                recovered = cid
                            break
                with self.p.lock:
                    if acc is not self.account or self.stop.is_set():
                        continue
                    if recovered and not acc.get("cid"):
                        acc.update(cid=recovered, linked=True)
                    self.status = "На связи"
                    for event in updates:
                        self.ingest(event)
                        acc["offset"] = event["update_id"] + 1
                    if updates:
                        self.p.save()
            except Exception as exc:
                if acc is self.account:
                    self.status = str(exc) if isinstance(exc, ApiError) else "Нет связи с Telegram. Повторяю…"
                self.stop.wait(7)

    def ingest(self, event):
        """Under profile lock. Edits and owner replies invalidate work already in progress."""
        acc = self.account
        if not acc:
            return
        owner = acc["owner"]
        m = event.get("message", {})
        if not owner and m.get("chat", {}).get("type") == "private" and not m.get("from", {}).get("is_bot"):
            if (m.get("text") == "/start " + self.pair and m["chat"]["id"] == m["from"]["id"]
                    and time.time() - 600 < m.get("date", 0)):
                acc["owner"] = m["from"]["id"]
                self.pair = secrets.token_urlsafe(18)
                self.p.log("telegram", "Аккаунт владельца проверен")
            return
        if not owner:
            return
        connection = event.get("business_connection")
        if connection:
            if connection.get("user", {}).get("id") == owner:
                self.pending.clear()
                self.history.clear()
                acc["cid"] = connection["id"]
                acc["linked"] = linked(connection, owner)
                if not acc["linked"]:
                    self.p.data["config"]["auto"] = False
                    self.p.data["config"]["adapt"] = False
                self.p.log("telegram", "Доступ к ответам получен" if acc["linked"] else "Ответы отключены в Telegram")
            return
        changed = event.get("edited_business_message") or event.get("deleted_business_messages")
        if changed and changed.get("business_connection_id") == acc.get("cid"):
            peer = str(changed["chat"]["id"])
            self.voices.forget_messages(peer, changed.get("message_ids", [changed.get("message_id")]))
            if "edited_business_message" in event:
                self.voices.observe(changed)
            self.pending.pop(peer, None)
            self.history.pop(peer, None)
            return
        m = event.get("business_message")
        if not m or m.get("chat", {}).get("type") != "private":
            return
        sender = m.get("from") or {}
        chat = m["chat"]
        peer = str(chat["id"])
        cid = m.get("business_connection_id")
        if not cid or m.get("sender_business_bot") or sender.get("is_bot") or chat["id"] in (owner, 777000):
            return
        if acc.get("cid") and acc["cid"] != cid:
            return
        if sender.get("id") == owner:
            self.voices.observe(m)
            if (self.p.data["config"]["auto"] or self.p.data["config"]["adapt"]) and m["date"] > time.time() - 1800:
                self.p.data["pause"][peer] = m["date"] + 1800
                self.pending.pop(peer, None)
                self.history.pop(peer, None)
            return
        if not self.p.data["config"]["auto"]:
            return
        if (sender.get("id") != chat["id"] or chat["id"] <= 0 or m["date"] < int(self.since)
                or time.time() - m["date"] > 180 or self.p.data["pause"].get(peer, 0) > time.time()):
            return
        key = f'{cid}/{peer}/{m["message_id"]}'
        if key in self.p.data["seen"]:
            return
        self.p.data["seen"].append(key)
        name = " ".join((chat.get("first_name") or "Собеседник").split())[:48]
        text = m.get("text", "").strip()
        blocked = (not text or len(text) > 2500 or m.get("has_protected_content") or m.get("forward_origin")
                   or m.get("via_bot") or text.startswith("/") or PRIVATE.search(text) or HANDOFF.search(text))
        old = self.pending.get(peer)
        if old and old["cid"] == cid:
            text = old["text"] + "\n" + text
        self.pending[peer] = dict(text=text[:3000] if not blocked else "", cid=cid, peer=peer, name=name,
                                  blocked=bool(blocked or len(text) > 3000 or (old and old["blocked"])),
                                  run=time.time()+3, gen=self.generation, date=m["date"], account=acc)
        if len(self.pending) > 60:
            self.pending.pop(next(iter(self.pending)))
            self.p.log("alert", "Слишком много чатов. Проверь Telegram.")

    def valid(self, job):
        return (not self.stop.is_set() and self.p.data["config"]["auto"]
                and self.pending.get(job["peer"]) is job and self.generation == job["gen"]
                and self.account is job["account"] and time.time() - job["date"] <= 180)

    def work(self):
        while not self.stop.wait(.4):
            with self.p.lock:
                job = next((j for j in self.pending.values() if j["run"] <= time.time()), None)
            if job:
                try:
                    self.process(job, Bot(job["account"]["token"]))
                except Exception:
                    with self.p.lock:
                        if self.valid(job):
                            self.p.log("alert", job["name"] + " · Не удалось ответить. Проверь чат и модель.")
                            self.p.save()
                finally:
                    with self.p.lock:
                        if self.pending.get(job["peer"]) is job:
                            self.pending.pop(job["peer"])
                        self.running = False

    def process(self, job, api):
        peer, cid, name = job["peer"], job["cid"], job["name"]
        def authorized():
            info = api.call("getBusinessConnection", business_connection_id=cid)
            return info.get("id") == cid and linked(info, job["account"]["owner"])

        if not authorized():
            return
        with self.p.lock:
            if not self.valid(job):
                return
            self.running = True
            self.account["linked"] = True
            self.account["cid"] = cid
            times = self.recent[peer]
            while times and times[0] < time.time() - 600:
                times.popleft()
            if job["blocked"] or len(times) >= 8:
                self.p.data["pause"][peer] = time.time() + 1800
                self.p.log("alert", name + " · Нужен твой ответ в Telegram")
                self.p.save()
                return
            config = dict(self.p.data["config"])
            config["voice"] = self.voices.instruction(peer)
            context = {"dialog": self.history.get(peer, [])[-6:],
                       "facts": [i["text"] for i in self.p.data["items"]
                                 if i["peer"] == peer and i["kind"] == "memory"][:6]}
        result = analyze(job["text"], config, context, external=True)
        if not authorized():
            return
        with self.p.lock:
            if not self.valid(job):
                return
            reply = result["reply"]
            if result["handoff"] or not reply or HANDOFF.search(reply) or PRIVATE.search(reply):
                self.p.data["pause"][peer] = time.time() + 1800
                self.p.log("alert", name + " · Оставлено тебе для личного ответа")
                self.p.save()
                return
            self.engine.capture(result, name, peer)
            self.p.save()
            times.append(time.time())
        if not self.valid(job):
            return
        try:
            api.call("sendMessage", chat_id=int(peer), business_connection_id=cid,
                     text="Sherlock · ИИ-помощник\n" + reply, link_preview_options={"is_disabled": True})
        except Exception:
            with self.p.lock:
                self.p.log("alert", name + " · Отправка не подтверждена. Проверь чат перед повтором.")
                self.p.save()
            return
        with self.p.lock:
            if self.valid(job):
                self.history[peer] = (context["dialog"] + [job["text"], reply])[-6:]
            self.p.log("telegram", "Ответил · " + name + "\n" + reply)
            self.p.save()
