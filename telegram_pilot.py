"""Private Telegram Bot API worker. Uses a dedicated bot, never a personal session."""
import http.client
import json
import re
import math
import secrets
import threading
import time

from desktop_brain import BrainError, PRIVATE, HANDOFF, analyze, resolve_reply
from desktop_voice import Voices
from desktop_replies import bare, turn
from desktop_openai import CloudError


class ApiError(Exception):
    pass


def permission_error(info, cid, owner):
    if not info or not isinstance(info, dict) or info.get("id") != cid:
        return "Неизвестная привязка. Проверь «Автоматизацию чатов» в Telegram."
    if not owner or (info.get("user") or {}).get("id") != owner:
        return "Владелец подключения не совпал. Проверь выбранный аккаунт."
    if not info.get("is_enabled"):
        return "Бот отключён в Telegram. Проверь «Автоматизацию чатов»."
    if not (info.get("rights") or {}).get("can_reply"):
        return "Бот не может отвечать. Включи разрешение на ответы в Telegram."
    return ""


def failure_hint(exc, stage):
    if isinstance(exc, CloudError):
        return "OpenAI · " + str(exc)
    if isinstance(exc, BrainError):
        return "Ollama · " + str(exc)
    if isinstance(exc, ApiError):
        return stage + " · " + str(exc)
    if isinstance(exc, TimeoutError):
        return stage + " · время ожидания истекло."
    if isinstance(exc, (OSError, http.client.HTTPException)):
        if stage == "Профиль":
            return "Профиль · не удалось записать данные. Проверь свободное место и доступ к папке SherlockAI."
        return stage + " · нет связи. Проверь подключение."
    # Only the class is useful for unexpected failures. Exception messages,
    # including HTTP URLs, may contain credentials, paths or private text.
    kind = type(exc).__name__
    return stage + " · внутренняя ошибка (" + kind + ")."


def check_connection(api, cid, owner):
    # This read is safe to retry after an interrupted connection. Sending is not.
    for attempt in range(2):
        try:
            info = api.call("getBusinessConnection", business_connection_id=cid)
            return permission_error(info, cid, owner)
        except (OSError, http.client.HTTPException):
            if attempt:
                raise
            time.sleep(.2)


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
                code = res.status
                reason = str(result.get("description", "")).lower()
                hint = {401: "Токен недействителен.", 403: "Нет доступа. Проверь права бота и выбранные чаты.",
                        409: "Бот занят другим приложением.", 429: "Telegram просит сделать паузу."}.get(
                            code, "Telegram отклонил запрос.")
                if "business_connection_invalid" in reason or "business connection not found" in reason:
                    hint = "Привязка устарела. Проверь подключение бота в «Автоматизации чатов»."
                elif "business_peer_invalid" in reason or "chat not found" in reason:
                    hint = "Чат недоступен. Проверь разрешённые чаты и дождись нового входящего сообщения."
                elif "business_bot_rights_required" in reason or "not enough rights" in reason:
                    hint = "Недостаточно прав для ответа в этом чате."
                raise ApiError(f"HTTP {code}. {hint}")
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
        # Legacy per-contact cooldowns must never suppress new incoming messages.
        if self.p.data.pop("pause", None):
            self.p.save()
        self.status = ""
        self.since = math.ceil(time.time())
        self.pair = secrets.token_urlsafe(18)
        self.wake = threading.Event()
        self.active = set()

    @property
    def running(self):
        return bool(self.active)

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
            self.status = ""
            self.p.save()
            self.wake.set()

    def start(self):
        for fn in (self.poll, self.work, self.work):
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
            # Cancel only an outstanding reply to a turn the owner just answered.
            # An unrelated delayed update must not swallow a newer incoming turn.
            current = self.pending.get(peer)
            if current and (m["message_id"] <= current["mid"] or m["date"] < current["date"]):
                return
            if current:
                self.pending.pop(peer, None)
            # Only fresh turns in an active, verified chat are used as context.
            # The text is RAM-only. Style statistics remain independent.
            text = (m.get("text") or "").strip()
            if (self.p.data["config"]["auto"] and acc.get("linked") and cid == acc.get("cid")
                    and m["date"] >= self.since and time.time() - m["date"] <= 180
                    and 0 < len(text) <= 1200 and not m.get("forward_origin") and not m.get("via_bot")
                    and not m.get("has_protected_content") and not text.startswith("/")
                    and not PRIVATE.search(text) and not HANDOFF.search(text)):
                dialog = self.history.get(peer, [])
                if current and not current["blocked"] and not current.get("dispatched"):
                    dialog = dialog + [turn("собеседник", current["text"])]
                self.history[peer] = (dialog + [turn("я", text)])[-6:]
            else:
                self.history.pop(peer, None)
            return
        if not self.p.data["config"]["auto"]:
            return
        if (sender.get("id") != chat["id"] or chat["id"] <= 0 or m["date"] < int(self.since)
                or time.time() - m["date"] > 180):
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
        if old and old.get("dispatched"):
            old = None
        if old and old["cid"] == cid:
            text = old["text"] + "\n" + text
        self.pending[peer] = dict(text=text[:3000] if not blocked else "", cid=cid, peer=peer, name=name,
                                  blocked=bool(blocked or len(text) > 3000 or (old and old["blocked"])),
                                  run=time.time()+.25, received=time.monotonic(), gen=self.generation, date=m["date"], mid=m["message_id"], account=acc)
        if len(self.pending) > 60:
            self.pending.pop(next(iter(self.pending)))
            self.p.log("alert", "Слишком много чатов. Проверь Telegram.")

    def valid(self, job):
        return (not self.stop.is_set() and self.p.data["config"]["auto"]
                and self.pending.get(job["peer"]) is job and self.generation == job["gen"]
                and self.account is job["account"] and not job.get("dispatched"))

    def work(self):
        while not self.stop.wait(.06):
            with self.p.lock:
                job = next((j for j in self.pending.values()
                            if j["peer"] not in self.active and j["run"] <= time.time()), None)
                if job:
                    self.active.add(job["peer"])
            if job:
                try:
                    job["stage"] = "Настройки бота"
                    self.process(job, Bot(job["account"]["token"]))
                except Exception as exc:
                    self.report(job, failure_hint(exc, job["stage"]))
                finally:
                    with self.p.lock:
                        if self.pending.get(job["peer"]) is job:
                            self.pending.pop(job["peer"])
                        self.active.discard(job["peer"])

    def report(self, job, hint):
        with self.p.lock:
            if (self.pending.get(job["peer"]) is job or job.get("dispatched")) and self.account is job["account"]:
                self.p.log("alert", job["name"] + " · " + hint)
                try:
                    self.p.save()
                except OSError:
                    self.p.rev += 1

    def process(self, job, api):
        peer, cid, name = job["peer"], job["cid"], job["name"]
        def authorized():
            problem = check_connection(api, cid, job["account"]["owner"])
            if problem:
                self.report(job, job["stage"] + " · " + problem)
                return False
            return True

        job["stage"] = "Telegram до генерации"
        if not self.valid(job) or not authorized():
            return
        with self.p.lock:
            if not self.valid(job):
                return
            job["stage"] = "Контекст чата"
            self.account["linked"] = True
            self.account["cid"] = cid
            config = self.engine.reply_config()
            config["voice"] = self.voices.instruction(peer)
            context = {"dialog": self.history.get(peer, [])[-6:],
                       "facts": [i["text"] for i in self.p.data["items"]
                                 if i["peer"] == peer and i["kind"] == "memory"][:6]}
        job["stage"] = "OpenAI" if config["provider"] == "openai" else "Ollama"
        result = None
        problem = ""
        if not job["blocked"]:
            try:
                result = analyze(job["text"], config, context, external=True)
            except Exception as exc:
                problem = failure_hint(exc, job["stage"])
        reply, reason = resolve_reply(job["text"], result, problem)
        reply = bare(reply)
        job["stage"] = "Telegram перед отправкой"
        if not self.valid(job) or not authorized():
            return
        with self.p.lock:
            if not self.valid(job):
                return
            job["stage"] = "Профиль"
            if reason:
                self.p.log("alert", name + " · " + reason)
            else:
                self.engine.capture(result, name, peer)
            self.p.save()
            # Claim the turn once. A network timeout is not proof of non-delivery.
            job["dispatched"] = True
        job["stage"] = "Отправка Telegram"
        try:
            api.call("sendMessage", chat_id=int(peer), business_connection_id=cid,
                     text=reply, link_preview_options={"is_disabled": True})
        except Exception as exc:
            self.report(job, failure_hint(exc, job["stage"]) + " Проверь чат перед повтором.")
            return
        job["stage"] = "Запись в журнал после отправки"
        with self.p.lock:
            if self.account is not job["account"]:
                return
            if not reason and self.pending.get(peer) is job and self.generation == job["gen"]:
                self.history[peer] = (context["dialog"] + [turn("собеседник", job["text"]),
                                                          turn("автоответ", reply)])[-6:]
            label = "Короткий ответ" if reason else "Ответил"
            elapsed = time.monotonic() - job["received"]
            self.p.log("telegram", f"{label} · {name} · {elapsed:.1f} с\n{reply}")
            self.p.save()
