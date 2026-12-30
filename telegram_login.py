"""Explicit, shared login protocol. No interaction with Tk, stdin or user messages."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
import os
import sys
import time

from telegram_network import telegram_client_options

ENV_PATH = (Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent / ".env")


class LoginProblem(Exception):
    """Only fixed, user-facing messages belong here."""


def credentials(api_id, api_hash):
    try:
        number = int(api_id)
    except (TypeError, ValueError):
        number = 0
    if not 0 < number < 2**31 or len(api_hash) != 32 or any(
        c not in "0123456789abcdefABCDEF" for c in api_hash
    ):
        raise LoginProblem("Проверь API ID и API hash на my.telegram.org.")
    return number, api_hash


@asynccontextmanager
async def connection(api_id, api_hash, network, session=""):
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    client = TelegramClient(StringSession(session), *credentials(api_id, api_hash),
                            flood_sleep_threshold=0, **telegram_client_options(network))
    try:
        # __aenter__ on TelegramClient calls start() and can request an unsolicited code.
        await asyncio.wait_for(client.connect(), 40)
        yield client
    finally:
        await client.disconnect()


async def verify_account(client, expected=None):
    if expected is not None and not await client.is_user_authorized():
        raise LoginProblem("Сессия недействительна. Подключи Telegram заново.")
    me = await client.get_me()
    if me is None or getattr(me, "bot", False):
        raise LoginProblem("Не удалось подтвердить личный аккаунт.")
    if expected is not None and me.id != int(expected):
        raise LoginProblem("Аккаунт не совпадает с владельцем сессии.")
    return me.id


async def check_saved(values):
    session = values["TELEGRAM_SESSION_STRING"]
    if not session or not values["TELEGRAM_OWNER_ID"]:
        raise LoginProblem("Сессия не настроена.")
    async with connection(values["TELEGRAM_API_ID"], values["TELEGRAM_API_HASH"],
                          values, session) as client:
        return await verify_account(client, values["TELEGRAM_OWNER_ID"])


async def scan_qr(client, display, attempts=4):
    """Install the update listener before showing a QR. Honour Telegram's expires."""
    for _ in range(attempts):
        login = await client.qr_login()
        seconds = (login.expires - datetime.now(timezone.utc)).total_seconds()
        if seconds <= 0:
            raise LoginProblem("QR уже истёк. Проверь системное время компьютера.")
        waiter = asyncio.create_task(login.wait())
        try:
            await asyncio.sleep(0)
            if not waiter.done():
                display(login.url, time.monotonic() + seconds)
            await waiter
            return
        except asyncio.TimeoutError:
            if datetime.now(timezone.utc) < login.expires:
                raise
        finally:
            waiter.cancel()
            await asyncio.gather(waiter, return_exceptions=True)
    raise LoginProblem("Время сканирования истекло. Запусти вход по QR ещё раз.")


def session_values(client, owner, api_id, api_hash, network, group=0):
    session = client.session.save()
    if not session:
        raise LoginProblem("Не удалось создать сессию.")
    return {"TELEGRAM_API_ID": api_id, "TELEGRAM_API_HASH": api_hash,
            "TELEGRAM_SESSION_STRING": session, "TELEGRAM_OWNER_ID": owner,
            "TELEGRAM_GROUP_ID": group, **network, "OLLAMA_MODEL": "auto"}


def env_value(value):
    if any(ch in value for ch in ("\r", "\n", "\0")):
        raise ValueError("Недопустимые символы в настройке")
    return value


def save_local_config(values, destination=ENV_PATH):
    lines = "".join(f"{key}={env_value(str(value))}\n" for key, value in values.items())
    fd = os.open(str(destination), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(lines)
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def authorization_error_message(exc):
    """Return useful advice without ever including exception text or credentials."""
    if isinstance(exc, LoginProblem):
        return str(exc)
    if isinstance(exc, FileExistsError):
        return "Файл .env уже существует. Настройки не изменены."
    if isinstance(exc, PermissionError):
        return "Нет прав для работы с .env. Открой приложение из личной папки с правом записи."
    if isinstance(exc, ImportError):
        return "Установи зависимости из requirements.txt и перезапусти приложение."
    kind = type(exc).__name__
    if kind == "PhoneCodeInvalidError":
        return "❌ Код не подходит к текущему запросу. Старые коды Desktop/Web не используй."
    if kind == "PhoneCodeExpiredError":
        return "❌ Срок действия кода истёк. Не запрашивай новый код многократно подряд."
    if kind in {"PhoneCodeEmptyError", "PhoneCodeHashEmptyError", "PhoneCodeHashInvalidError"}:
        return "❌ Запрос кода недействителен. Следующую попытку делай позже."
    if kind in {"SessionPasswordNeededError", "PasswordHashInvalidError"}:
        return "❌ Требуется корректный пароль двухэтапной проверки Telegram."
    if kind in {"FloodWaitError", "PhoneNumberFloodError", "PhonePasswordFloodError"}:
        seconds = getattr(exc, "seconds", None)
        wait = f" Подожди не менее {int(seconds)} секунд." if type(seconds) is int and 0 < seconds < 864000 else ""
        return "❌ Telegram ограничил число попыток авторизации." + wait
    if kind in {"IncompleteReadError", "ConnectionError", "ConnectionResetError", "TimeoutError",
                "ServerClosedConnectionError", "InvalidBufferError"} or isinstance(exc, (ConnectionError, OSError, asyncio.TimeoutError, asyncio.IncompleteReadError)):
        return "❌ Соединение разорвалось во время авторизации. Это не подтверждает ошибку кода."
    if kind in {"ApiIdInvalidError", "ApiIdPublishedFloodError"}:
        return "❌ Telegram отклонил API ID приложения. Проверь личные ключи на my.telegram.org."
    return f"❌ Ошибка авторизации ({kind}). Секретные данные не выводятся."
