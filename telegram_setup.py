"""Interactive local-only personal Telegram authorization. No sessions uploaded."""
import asyncio
from getpass import getpass
import sys
import time

from telegram_network import telegram_client_options
from telegram_login import (
    ENV_PATH, LoginProblem, authorization_error_message, connection, credentials,
    save_local_config, scan_qr, session_values, verify_account,
)


def delivery_hint(sent):
    """Only show the delivery channel, never the raw server response or code hash."""
    kind = type(getattr(sent, "type", None)).__name__
    descriptions = {
        "SentCodeTypeApp": "служебный чат Telegram на уже подключённых устройствах",
        "SentCodeTypeSms": "SMS на номер аккаунта",
        "SentCodeTypeCall": "телефонный звонок",
        "SentCodeTypeFlashCall": "входящий проверочный звонок",
        "SentCodeTypeMissedCall": "пропущенный звонок",
        "SentCodeTypeEmailCode": "электронная почта, привязанная к входу Telegram",
        "SentCodeTypeFragmentSms": "Fragment (см. инструкции Telegram)",
        "SentCodeTypeFirebaseSms": "проверка через официальное мобильное приложение",
        "SentCodeTypeSetUpEmailRequired": "сначала требуется настройка почты в официальном Telegram",
    }
    return descriptions.get(kind, "способ не определён текущей версией программы")


def next_delivery_hint(sent):
    """Describe Telegram's next permitted delivery method without exposing hashes."""
    kind = type(getattr(sent, "next_type", None)).__name__
    descriptions = {
        "CodeTypeApp": "служебное уведомление Telegram",
        "CodeTypeSms": "SMS",
        "CodeTypeCall": "телефонный звонок",
        "CodeTypeFlashCall": "короткий входящий звонок",
        "CodeTypeMissedCall": "пропущенный звонок",
        "CodeTypeFragmentSms": "Fragment",
        "CodeTypeEmailCode": "электронная почта",
    }
    return descriptions.get(kind, "Telegram не сообщил альтернативный способ")


def delivery_timeout(sent):
    value = getattr(sent, "timeout", None)
    return value if type(value) is int and value >= 0 else None


async def request_alternative_code(client, phone, sent):
    """Ask Telegram for its advertised next code method, only after user consent."""
    if not getattr(sent, "next_type", None):
        raise RuntimeError("Telegram не предоставил альтернативный способ доставки")
    phone_hash = getattr(sent, "phone_code_hash", None)
    if not phone_hash:
        raise RuntimeError("Telegram не предоставил идентификатор запроса кода")
    from telethon.tl.functions.auth import ResendCodeRequest
    return await client(ResendCodeRequest(phone, phone_hash))


def print_login_qr(url):
    """Render the one-time Telegram login URL as a terminal QR without logging it."""
    import qrcode

    code = qrcode.QRCode(border=4)
    code.add_data(url)
    code.make(fit=True)
    code.print_ascii(out=sys.stdout, tty=False)


def ask_network_settings():
    print("Подключение: 1 — MTProto-прокси, 2 — напрямую через IPv6, 3 — напрямую через IPv4")
    choice = input("Выбери способ подключения [2]: ").strip() or "2"
    if choice not in {"1", "2", "3"}:
        raise ValueError("Выбери 1, 2 или 3")
    values = {"TELEGRAM_PROXY_TYPE": "none", "TELEGRAM_USE_IPV6": str(choice == "2").lower()}
    if choice == "1":
        print("Введи параметры проверенного MTProto-прокси. Секрет вводится скрыто.")
        values.update({
            "TELEGRAM_PROXY_TYPE": "mtproto",
            "TELEGRAM_PROXY_HOST": input("Адрес MTProto (hostname): ").strip(),
            "TELEGRAM_PROXY_PORT": input("Порт MTProto [443]: ").strip() or "443",
            "TELEGRAM_PROXY_SECRET": getpass("Секрет MTProto (ввод скрыт): ").strip(),
        })
    telegram_client_options(values)  # Validate before contacting Telegram.
    return values


def show_qr(url, deadline):
    print("Telegram на телефоне → Настройки → Устройства → Подключить устройство.")
    print("Сканируй последний QR. Он обновится автоматически. Не пересылай его.")
    print_login_qr(url)


async def authorize_phone(client, phone):
    if not phone.startswith("+") or not phone[1:].isdigit():
        raise LoginProblem("Номер должен быть в международном формате, например +7…")
    sent = await client.send_code_request(phone)
    for attempt in range(2):
        timeout = delivery_timeout(sent) or 0
        ready_at = time.monotonic() + timeout
        print("Telegram указал способ доставки:", delivery_hint(sent))
        can_resend = not attempt and getattr(sent, "next_type", None)
        if can_resend:
            print(f"R — {next_delivery_hint(sent)} через {timeout} сек.")
        else:
            print("Повторная отправка недоступна.")
        code = getpass("Введи код или Q для входа по QR (ввод скрыт): ").strip()
        if code.casefold() == "q":
            return await scan_qr(client, show_qr)
        if code.casefold() == "r" and can_resend:
            remaining = ready_at - time.monotonic()
            if remaining > 0:
                print(f"До повторной отправки осталось {remaining:.0f} сек.")
                await asyncio.sleep(remaining)
            sent = await request_alternative_code(client, phone, sent)
            continue
        if not code or code.casefold() == "r" or not getattr(sent, "phone_code_hash", None):
            raise LoginProblem("Нет кода или действующего запроса. Используй вход по QR.")
        await client.sign_in(phone=phone, code=code, phone_code_hash=sent.phone_code_hash)
        return


async def authorize():
    from telethon.errors import SessionPasswordNeededError

    if ENV_PATH.exists():
        raise LoginProblem("Файл .env уже существует. Ничего не перезаписано.")
    if input("Старая скомпрометированная сессия отозвана? Напиши ДА: ").strip() != "ДА":
        return 1
    api_id, api_hash = credentials(input("Telegram API ID: ").strip(),
                                   getpass("Telegram API hash (ввод скрыт): ").strip())
    network = ask_network_settings()
    method = input("Способ входа: 1 — код Telegram, 2 — QR с телефона [2]: ").strip() or "2"
    if method not in ("1", "2"):
        raise LoginProblem("Выбери 1 или 2.")
    phone = input("Номер телефона (+...): ").strip() if method == "1" else None
    raw_group = input("ID группы с темами (можно оставить пустым): ").strip()
    try:
        group = int(raw_group or "0")
        if group > 0:
            raise ValueError
    except ValueError:
        raise LoginProblem("ID группы должен быть отрицательным числом.") from None

    async with connection(api_id, api_hash, network) as client:
        try:
            if method == "2":
                await scan_qr(client, show_qr)
            else:
                await authorize_phone(client, phone)
        except SessionPasswordNeededError:
            await client.sign_in(password=getpass("Пароль двухэтапной защиты (ввод скрыт): "))
        owner = await verify_account(client)
        save_local_config(session_values(client, owner, api_id, api_hash, network, group))
    print("Аккаунт подтверждён. Сессия сохранена локально в .env. Не пересылай этот файл.")
    print("Проверка: python run_local.py telegram_check.py")
    if not group:
        print("Перед запуском secretary.py впиши TELEGRAM_GROUP_ID в .env.")
    return 0


def main():
    # Windows may use an ANSI code page when stdout is a PowerShell pipe.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        return asyncio.run(authorize())
    except KeyboardInterrupt:
        print("\nНастройка отменена. Секреты не сохранены.")
        return 130
    except Exception as exc:
        print(authorization_error_message(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
