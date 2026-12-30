"""Read-only Telegram connectivity check: sends no messages, saves no session."""
import asyncio
import os

from telegram_login import authorization_error_message, check_saved


async def check():
    try:
        await check_saved(os.environ)
    except Exception as exc:
        print(authorization_error_message(exc))
        return 1
    print("Telegram подключён. Аккаунт подтверждён, сообщения никому не отправлены.")
    return 0


def main():
    try:
        return asyncio.run(check())
    except (KeyboardInterrupt, SystemExit):
        print("Проверка прервана.")
        return 130
    except Exception:
        print("❌ Не удалось подключиться. Проверь сеть, сессию и конфигурацию.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
