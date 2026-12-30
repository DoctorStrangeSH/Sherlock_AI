"""Optional local rewriting of the owner's input. Never accept chat history."""
import http.client
import json
from urllib.parse import urlsplit

from contact_style import style_instruction
from draft_queue import MAX_REPLY_LENGTH
from local_ai import OLLAMA_URL
from telegram_login import LoginProblem


def post(endpoint, data):
    # No proxy, redirects, externally hosted Ollama or automatic model selection.
    address = urlsplit(OLLAMA_URL)
    if (address.scheme != "http" or address.hostname not in ("localhost", "127.0.0.1", "::1")
            or address.username or address.path not in ("", "/")):
        raise LoginProblem("Для этой функции нужна локальная Ollama.")
    host = "::1" if address.hostname == "::1" else "127.0.0.1"
    client = http.client.HTTPConnection(host, address.port or 11434, timeout=30)
    try:
        client.request("POST", endpoint, body=json.dumps(data).encode(), headers={"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise OSError
        return json.loads(response.read(2_000_000))
    finally:
        client.close()


def rewrite(text, model, tone, cancel_event):
    if not model or "cloud" in model.casefold():
        raise LoginProblem("Выбери установленную локальную модель в настройках.")
    info = post("/api/show", {"model": model})
    if info.get("remote_host") or info.get("remote_model") or not info.get("model_info"):
        raise LoginProblem("Модель не подтверждена как локальная.")
    if cancel_event.is_set():
        return
    result = post("/api/chat", {
        "model": model, "stream": False, "think": False,
        "messages": [
            {"role": "system", "content": "Переформулируй мой текст, сохрани смысл и факты. "
             "Не добавляй обещания или сведения. Верни только текст. " + style_instruction(tone)},
            {"role": "user", "content": text},
        ],
        "options": {"num_predict": 550},
    })
    suggestion = result["message"]["content"].strip()
    if not 0 < len(suggestion) <= MAX_REPLY_LENGTH or result.get("done_reason") == "length":
        raise LoginProblem("Не удалось получить полный вариант. Сократи исходный текст.")
    return suggestion


def writing_worker(text, model, tone, events, serial, *, cancel_event):
    try:
        result = rewrite(text, model, tone, cancel_event)
        error = ""
    except LoginProblem as exc:
        result, error = None, str(exc)
    except Exception:
        result, error = None, "Проверь локальную модель в настройках. Твой черновик сохранён."
    if not cancel_event.is_set():
        events.publish("telegram_desk", serial, result, error)
