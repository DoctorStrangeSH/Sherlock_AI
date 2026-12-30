"""One owner, one shared local state. UI and Telegram use separate model contexts."""
from datetime import date
import json
import threading
import time
import math

from desktop_voice import simulated

from desktop_brain import KINDS, STYLES, PRIVATE, HANDOFF, analyze, fallback, models, date_value
from model_selection import choose_model
from telegram_pilot import ApiError, Pilot


class Engine:
    def __init__(self, profile):
        self.profile = profile
        self.d = profile.data
        self.stop = threading.Event()
        self.pilot = Pilot(self)
        self.available = []
        self.thinking = False
        self.scanning = False
        self.epoch = 0
        self.notify = lambda text: None

    def start(self):
        self.pilot.start()
        threading.Thread(target=self.monitor, daemon=True).start()

    def scan(self):
        if self.scanning:
            return
        self.scanning = True
        try:
            self.available = models()
        except Exception:
            self.available = []
        finally:
            self.scanning = False

    def monitor(self):
        while not self.stop.is_set():
            self.scan()
            with self.profile.lock:
                self.pilot.voices.prune()
                if self.pilot.voices.expired:
                    self.profile.save()
                    self.pilot.voices.expired = False
                today = date.today().isoformat()
                tasks = self.due()
                if tasks and self.d["config"]["tips"] and self.d.get("notified") != today:
                    self.d["notified"] = today
                    self.profile.log("tip", "На сегодня и раньше · " + str(len(tasks)) + ". Начни с «" + tasks[0]["text"][:100] + "».")
                    self.profile.save()
                    try:
                        self.notify("Есть дела на сегодня. Открой Sherlock.")
                    except Exception:
                        pass
            self.stop.wait(60)

    def due(self):
        return sorted([i for i in self.d["items"] if i["kind"] == "task" and not i["done"]
                       and i["due"] and i["due"] <= date.today().isoformat()], key=lambda i: i["due"])

    def state(self):
        with self.profile.lock:
            a = self.pilot.account
            bot = dict(name=a.get("name", ""), paired=bool(a.get("owner")), linked=a.get("linked", False),
                       status=self.pilot.status, working=self.pilot.running,
                       pair=self.pilot.pair if a and not a.get("owner") else "")
            try:
                selected = choose_model(self.available, self.d["config"]["model"])
            except ValueError:
                selected = ""
            # Do not expose credentials, Telegram IDs or protocol offsets to the renderer.
            return json.loads(json.dumps(dict(rev=self.profile.rev, config=self.d["config"], bot=bot,
                voices=self.pilot.voices.describe(), chat=self.d["chat"], events=self.d["events"], models=self.available,
                selected=selected, scanning=self.scanning, busy=self.thinking, stored=bool(self.profile.path),
                items=[{k: v for k, v in i.items() if k != "peer"} for i in self.d["items"]])))

    def capture(self, result, name="", peer=""):
        added = []
        if self.d["config"]["capture"]:
            for i in result["items"]:
                if self.profile.record(**i, source=name, peer=peer):
                    added.append(i["text"])
        if added:
            self.profile.log("capture", ("Из чата · " + name if name else "Из разговора") +
                             " · записано " + str(len(added)))
        if self.d["config"]["tips"] and result["tip"]:
            self.profile.log("tip", (name + " · " if name else "") + result["tip"])
        return added

    def chat(self, text):
        with self.profile.lock:
            if self.thinking:
                raise ApiError("Дождись ответа.")
            if PRIVATE.search(text):
                raise ApiError("Похоже на секретные данные. Убери их из сообщения.")
            self.thinking = True
            context = {"история": self.d["chat"][-8:], "записи": [
                [i["kind"], i["text"], i["due"]] for i in self.d["items"] if not i["done"] and not i["peer"]][:18]}
            self.d["chat"].append(dict(role="user", text=text))
            config = dict(self.d["config"])
            self.profile.save()
            epoch = self.epoch

        def work():
            try:
                try:
                    result = analyze(text, config, context)
                except Exception:
                    result = fallback(text, date.today())
                    if not result["items"] or not config["capture"]:
                        result["reply"] = "Модель недоступна. Проверь Ollama в настройках."
                    else:
                        result["reply"] = "Разобрал по простым правилам. Модель недоступна."
                with self.profile.lock:
                    if epoch != self.epoch:
                        return
                    added = self.capture(result)
                    self.d["chat"].append(dict(role="assistant", text=result["reply"] or "Готово.",
                                                added=added, tip=result["tip"] if config["tips"] else ""))
                    self.profile.save()
            finally:
                self.thinking = False
        threading.Thread(target=work, daemon=True).start()

    def action(self, op, data):
        if op == "style_demo":
            tags, _ = simulated(data.get("examples", "")[:3000])
            return {"tags": tags}
        if op == "preview":
            text = data["text"].strip()
            if not 0 < len(text) <= 1600:
                raise ApiError("Введи пример сообщения.")
            if PRIVATE.search(text) or HANDOFF.search(text):
                return {"preview": "Оставлю это сообщение тебе для личного ответа."}
            with self.profile.lock:
                cfg = dict(self.d["config"])
                if data.get("voice"):
                    peer = self.pilot.voices.find(data["voice"])
                    cfg["voice"] = self.pilot.voices.instruction(peer)
                    if not cfg["voice"]:
                        raise ApiError("У этого чата пока нет активного стиля.")
                elif data.get("examples"):
                    _, cfg["voice"] = simulated(data["examples"][:3000])
                    if not cfg["voice"]:
                        raise ApiError("Нужны три подходящие реплики, каждая с новой строки.")
            try:
                result = analyze(text, cfg, {}, external=True)
            except Exception:
                raise ApiError("Не удалось получить ответ. Проверь локальную модель Ollama.")
            if result["handoff"] or not result["reply"] or HANDOFF.search(result["reply"]):
                return {"preview": "Оставлю это сообщение тебе для личного ответа."}
            preview = "Sherlock · ИИ-помощник\n" + result["reply"]
            if self.d["config"]["capture"] and result["items"]:
                preview += "\n\nЧто запишу\n" + "\n".join("· " + i["text"] for i in result["items"])
            return {"preview": preview}
        if op == "state":
            return self.state()
        if op == "connect":
            self.pilot.connect(data["token"])
        elif op == "disconnect":
            self.pilot.disconnect()
        elif op == "scan":
            self.scan()
        elif op == "chat":
            text = data["text"].strip()
            if not 0 < len(text) <= 3000:
                raise ApiError("Введи до 3000 символов.")
            self.chat(text)
        else:
            with self.profile.lock:
                self.update(op, data)
                self.profile.save()
        return self.state()

    def update(self, op, data):
        cfg = self.d["config"]
        if op == "config":
            k, val = data["key"], data["value"]
            if k in ("tips", "capture", "auto", "adapt") and type(val) is bool:
                if k == "adapt":
                    if val and not self.pilot.account.get("owner"):
                        raise ApiError("Подтверди свой аккаунт в Telegram.")
                    self.d["adapt_since"] = math.ceil(time.time())
                    self.pilot.cancel()
                if k == "auto":
                    if val and not self.pilot.account.get("owner"):
                        raise ApiError("Сначала свяжи Telegram с этим компьютером.")
                    if val and not self.state()["selected"]:
                        raise ApiError("Выбери доступную локальную модель в настройках.")
                    self.pilot.cancel()
                    self.profile.log("telegram", "Автопилот включён" if val else "Автопилот на паузе")
            elif k == "model" and (val == "" or val in self.available):
                self.pilot.cancel()
            elif k != "tone" or val not in STYLES:
                raise ApiError("Проверь настройку.")
            cfg[k] = val
        elif op in ("voice_toggle", "voice_forget", "voice_clear"):
            voices = self.pilot.voices
            if op == "voice_clear":
                voices.rows.clear()
                self.d["config"]["adapt"] = False
                self.pilot.cancel()
                return
            peer = voices.find(data.get("id"))
            if not peer:
                raise ApiError("Профиль чата уже удалён.")
            self.pilot.pending.pop(peer, None)
            self.pilot.history.pop(peer, None)
            if op == "voice_forget":
                del voices.rows[peer]
            else:
                row = voices.rows[peer]
                row["enabled"] = not row["enabled"]
        elif op == "clear":
            self.epoch += 1
            self.d["chat"].clear()
        elif op in ("edit", "toggle", "delete", "add"):
            item = next((i for i in self.d["items"] if i["id"] == data.get("id")), None)
            if not item and op != "add":
                raise ApiError("Запись не найдена.")
            if op == "delete":
                self.d["items"].remove(item)
                self.pilot.history.pop(item["peer"], None)
                self.pilot.pending.pop(item["peer"], None)
            elif op == "toggle" and item["kind"] == "task":
                item["done"] = not item["done"]
            else:
                text, kind = data["text"].strip(), data["kind"]
                due = date_value(data.get("due")) if kind == "task" else ""
                if kind not in KINDS or not 0 < len(text) <= 500:
                    raise ApiError("Проверь тип и длину записи.")
                if op == "edit":
                    item.update(text=text, kind=kind, due=due, done=False)
                elif not self.profile.record(kind, text, due):
                    raise ApiError("Такая запись уже есть.")
        elif op == "clear_events":
            self.d["events"].clear()
        else:
            raise ApiError("Неизвестная команда.")
