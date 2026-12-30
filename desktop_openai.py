"""Optional Telegram generator. No SDK debug logs, redirects or credentials in state."""
import http.client
import json
import re

MODEL = "gpt-5.4-mini"


class CloudError(ValueError):
    pass


def valid_key(key):
    return isinstance(key, str) and bool(re.fullmatch(r"sk-[A-Za-z0-9_-]{20,500}", key))


def complete(key, messages, schema):
    if not valid_key(key):
        raise CloudError("Проверь ключ OpenAI в настройках.")
    body = {"model": MODEL, "messages": messages, "store": False,
            "reasoning_effort": "none", "max_completion_tokens": 550,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "telegram_reply", "strict": True, "schema": schema}}}
    conn = http.client.HTTPSConnection("api.openai.com", timeout=18)
    try:
        conn.request("POST", "/v1/chat/completions", json.dumps(body).encode(),
                     {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        res = conn.getresponse()
        if res.status != 200:
            hint = {401: "Проверь API-ключ.", 403: "Нет доступа к модели.",
                    429: "Проверь лимиты и баланс API.", 400: "Запрос отклонён."}
            raise CloudError(f"HTTP {res.status}. " + hint.get(res.status, "Проверь доступ к API."))
        choice = json.loads(res.read(1_000_000))["choices"][0]
        if choice["finish_reason"] != "stop" or choice["message"].get("refusal"):
            raise CloudError("Модель не завершила ответ.")
        return choice["message"]["content"]
    except CloudError:
        raise
    except (OSError, http.client.HTTPException):
        raise CloudError("Нет связи с OpenAI. Проверь интернет.") from None
    except (KeyError, TypeError, IndexError, AttributeError, ValueError):
        raise CloudError("Не удалось прочитать ответ OpenAI.") from None
    finally:
        conn.close()
