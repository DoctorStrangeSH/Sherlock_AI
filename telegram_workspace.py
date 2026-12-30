"""One account per desktop workspace. Network calls are explicit and bounded."""
import asyncio
from dataclasses import dataclass, field
import re
import unicodedata

from draft_queue import DraftQueue, MAX_DRAFTS, MAX_REPLY_LENGTH
from run_local import load_local_environment
from telegram_login import LoginProblem, authorization_error_message, connection, verify_account

HISTORY_LIMIT = 5


@dataclass(frozen=True)
class Person:
    user_id: int
    name: str
    username: str = ""
    access_hash: int = field(default=0, repr=False)

    @property
    def title(self):
        handle = "  @" + self.username if self.username else ""
        return f"{self.name}{handle}  ·  ID {self.user_id}"


def person(user, owner):
    # The numeric ID, never a mutable username, binds a draft to its destination.
    if (getattr(user, "id", 0) <= 0 or user.id in (owner, 777000)
            or not getattr(user, "access_hash", None)
            or any(getattr(user, key, False) for key in
                   ("bot", "deleted", "is_self", "scam", "fake", "support", "min"))):
        raise LoginProblem("Выбери личный аккаунт. Боты и служебные чаты недоступны.")
    name = " ".join(filter(None, (user.first_name, user.last_name)))
    name = "".join(c for c in name if unicodedata.category(c) not in ("Cf", "Cc"))
    return Person(user.id, " ".join(name.split())[:45] or "Без имени",
                  user.username or "", user.access_hash)


def username(value):
    value = value.strip().removeprefix("@")
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{2,31}", value):
        raise LoginProblem("Введи @username или выбери человека из контактов.")
    return "@" + value


class Workspace:
    """Only UI-thread code mutates this state. A preview is an immutable snapshot."""
    def __init__(self, owner, clock=None):
        self.owner = owner
        self.people = {owner: Person(owner, "Избранное")}
        self.queue = DraftQueue(clock)
        self.ids = {}

    def allow(self, item):
        if item.user_id in self.people:
            return
        if len(self.people) >= MAX_DRAFTS:
            raise LoginProblem("Сначала убери один контакт из списка.")
        if item.user_id <= 0 or not item.access_hash:
            raise LoginProblem("Нет данных адресата.")
        self.people[item.user_id] = item

    def revoke(self, key):
        if key == self.owner:
            return
        self.discard(key)
        self.people.pop(key, None)

    def discard(self, key):
        self.ids.pop(key, None)
        self.queue.cancel_for_contact(key)

    def draft(self, key):
        return self.queue.peek(self.ids.get(key))

    def write(self, key, text):
        if key not in self.people:
            raise LoginProblem("Нет доступа к контакту.")
        if not text.strip():
            self.discard(key)
            return
        if len(text.strip()) > MAX_REPLY_LENGTH:
            raise LoginProblem(f"Допустимо до {MAX_REPLY_LENGTH} символов.")
        old = self.draft(key)
        if old:
            return self.queue.edit(old.draft_id, text, enabled=True, allowed_ids=self.people)
        draft = self.queue.add(key, self.people[key].name, text)
        self.ids[key] = draft.draft_id
        return draft

    def confirm(self, key, snapshot):
        if (snapshot is None or snapshot.recipient_id != key or self.draft(key) != snapshot
                or key not in self.people):
            raise LoginProblem("Черновик изменился или истёк. Проверь текст ещё раз.")
        taken = self.queue.take_for_send(snapshot.draft_id, enabled=True, allowed_ids=self.people)
        if taken is None:
            raise LoginProblem("Отправка недоступна.")
        self.ids.pop(key, None)
        return self.people[key], taken


async def perform(client, owner, action, data):
    from telethon.tl import types, functions

    if action == "lookup":
        user = await client.get_entity(username(data))
        if not isinstance(user, types.User):
            raise LoginProblem("Этот адрес не относится к личному аккаунту.")
        return person(user, owner)
    if action == "contacts":
        result = await client(functions.contacts.GetContactsRequest(hash=0))
        choices = []
        for user in result.users:
            if isinstance(user, types.User) and user.contact:
                try:
                    choices.append(person(user, owner))
                except LoginProblem:
                    continue
        return sorted(choices, key=lambda x: x.name.casefold())

    if action not in ("history", "send"):
        raise LoginProblem("Неизвестное действие.")
    target, draft = data
    if target.user_id == owner:
        peer = types.InputPeerSelf()
    else:
        peer = types.InputPeerUser(target.user_id, target.access_hash)
        user = await client.get_entity(peer)
        if not isinstance(user, types.User) or person(user, owner) != target:
            raise LoginProblem("Данные контакта изменились. Убери его и добавь заново.")
    if action == "history":
        messages = await client.get_messages(peer, limit=HISTORY_LIMIT)
        lines = []
        for message in reversed(messages):
            if (not message or not message.is_private or message.chat_id != target.user_id
                    or getattr(message, "ttl_period", None) or getattr(message, "noforwards", False)
                    or getattr(message, "action", None)
                    or getattr(getattr(message, "media", None), "ttl_seconds", None)):
                continue
            author = "Ты" if message.out else target.name
            stamp = message.date.astimezone().strftime("%d.%m %H:%M")
            text = message.message or "[Вложение]"
            if len(text) > 1800:
                text = text[:1800] + "…"
            lines.append((f"{author}  ·  {stamp}", text, message.out))
        ids = [m.id for m in messages if m and m.is_private and m.chat_id == target.user_id]
        if ids and target.user_id != owner:
            await client.send_read_acknowledge(peer, max_id=max(ids))
        return lines
    if (not draft or draft.recipient_id != target.user_id
            or not 0 < len(draft.reply.strip()) <= MAX_REPLY_LENGTH):
        raise LoginProblem("Проверь адресата и текст.")
    result = await client.send_message(peer, draft.reply, parse_mode=None, link_preview=False)
    if not getattr(result, "id", None):
        raise LoginProblem("Нет подтверждения доставки. Проверь чат перед повтором.")
    return result.id


async def request(path, owner, action, data):
    env = load_local_environment(path, inherited={})
    if int(env["TELEGRAM_OWNER_ID"]) != owner or not env["TELEGRAM_SESSION_STRING"]:
        raise LoginProblem("Сессия изменилась. Подключись заново.")
    async with connection(env["TELEGRAM_API_ID"], env["TELEGRAM_API_HASH"],
                          env, env["TELEGRAM_SESSION_STRING"]) as client:
        await verify_account(client, owner)
        return await perform(client, owner, action, data)


def network_worker(path, owner, action, data, events, serial, *, cancel_event):
    async def run():
        task = asyncio.create_task(asyncio.wait_for(request(path, owner, action, data), 50))
        try:
            while not task.done():
                if cancel_event.is_set():
                    task.cancel()
                    return
                await asyncio.wait({task}, timeout=.1)
            return await task
        finally:
            await asyncio.gather(task, return_exceptions=True)

    try:
        result = asyncio.run(run())
        error = ""
    except Exception as exc:
        result = None
        if isinstance(exc, LoginProblem):
            error = str(exc)
        elif type(exc).__name__ == "FloodWaitError":
            error = authorization_error_message(exc)
        elif action == "send":
            error = "Нет подтверждения отправки. Проверь чат в Telegram перед повтором."
        elif action == "lookup" and isinstance(exc, ValueError):
            error = "Аккаунт не найден. Проверь @username."
        else:
            error = "Не удалось выполнить запрос. Проверь подключение и сессию Telegram."
    if not cancel_event.is_set():
        events.publish("telegram_desk", serial, result, error)
