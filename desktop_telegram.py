"""Legacy manual login worker for compatibility checks. Not loaded by the new desktop."""
import asyncio
from contextlib import suppress
import queue

from run_local import load_local_environment
from telegram_login import (
    authorization_error_message, check_saved, connection,
    save_local_config, scan_qr, session_values, verify_account,
)


async def wait_password(answers):
    while True:
        try:
            return answers.get_nowait()
        except queue.Empty:
            await asyncio.sleep(.1)


async def login_flow(path, setup, publish, answers, cancel_event):
    if setup is None:
        return await check_saved(load_local_environment(path, inherited={}))
    if path.exists():
        raise FileExistsError
    import qrcode
    from telethon.errors import SessionPasswordNeededError

    api_id, api_hash, ipv6 = setup
    network = {"TELEGRAM_USE_IPV6": str(ipv6).lower(), "TELEGRAM_PROXY_TYPE": "none"}

    def display(url, deadline):
        qr = qrcode.QRCode(border=4)
        qr.add_data(url)
        publish("scan", qr.get_matrix(), deadline)

    async with connection(api_id, api_hash, network) as client:
        try:
            await scan_qr(client, display)
        except SessionPasswordNeededError:
            publish("password")
            password = await asyncio.wait_for(wait_password(answers), 180)
            await client.sign_in(password=password)
        owner = await verify_account(client)
        if not cancel_event.is_set():
            values = session_values(client, owner, api_id, api_hash, network)
            save_local_config(values, path)
            return owner


def telegram_worker(path, setup, events, attempt, answers, *, cancel_event):
    def publish(*payload):
        if not cancel_event.is_set():
            events.publish("telegram", attempt, *payload)

    async def run():
        task = asyncio.create_task(login_flow(path, setup, publish, answers, cancel_event))
        try:
            while not task.done():
                if cancel_event.is_set():
                    return
                await asyncio.wait({task}, timeout=.1)
            return await task
        finally:
            if not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    try:
        owner = asyncio.run(run())
    except (KeyError, ValueError) as exc:
        publish("error", "Проверь параметры Telegram в .env. Файл оставлен без изменений."
                if setup is None else authorization_error_message(exc))
    except Exception as exc:
        publish("error", authorization_error_message(exc))
    else:
        publish("success", owner)
