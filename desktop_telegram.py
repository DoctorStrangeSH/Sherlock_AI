"""Private, explicitly initiated Telegram login and handoff to the verified account."""
import asyncio
from contextlib import suppress
import math
import queue
import time
import tkinter as tk
from tkinter import ttk

from desktop_messages import Messages
from desktop_theme import (
    ACCENT, BACKGROUND, FONT, INPUT, MUTED, SURFACE, TEXT, WARN,
    Action, heading, panel, scroller,
)
from run_local import load_local_environment
from telegram_login import (
    ENV_PATH, LoginProblem, authorization_error_message, check_saved, connection,
    credentials, save_local_config, scan_qr, session_values, verify_account,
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


class TelegramPage:
    def __init__(self, app):
        self.app = app
        self.page = tk.Frame(app.content_area, bg=BACKGROUND)
        self.desk = None
        self.setup = tk.Frame(self.page, bg=BACKGROUND)
        self.canvas, self.inner = scroller(self.setup)
        self.attempt = 0
        self.handle_task = self.timer = self.answers = None
        self.path = ENV_PATH

    def leave(self):
        if self.desk:
            if self.app.closing:
                self.desk.destroy()
                self.desk = None
            else:
                self.desk.hide()
            return
        self.attempt += 1
        if self.handle_task:
            self.handle_task.cancel()
            self.handle_task = None
        self.answers = None
        self.reset()

    def reset(self):
        if self.timer:
            self.page.after_cancel(self.timer)
            self.timer = None
        for child in self.inner.winfo_children():
            child.destroy()
        self.canvas.yview_moveto(0)

    def card(self, title, caption):
        self.reset()
        heading(self.inner, "Telegram", "Личный аккаунт  /  Подключение устройства")
        surface, body = panel(self.inner, pad=23)
        surface.pack(fill="x", padx=28)
        tk.Label(body, text=title, bg=SURFACE, fg=TEXT,
                 font=(FONT, -21, "bold")).pack(anchor="w")
        tk.Label(body, text=caption, bg=SURFACE, fg=MUTED, justify="left",
                 font=(FONT, -14), wraplength=519).pack(anchor="w", pady=(6, 18))
        return body

    @staticmethod
    def field(parent, label, hidden=False):
        tk.Label(parent, text=label, bg=SURFACE, fg=TEXT, font=(FONT, -13, "bold")).pack(anchor="w")
        field = tk.Entry(parent, bg=INPUT, fg=TEXT, relief="flat", show="•" if hidden else "",
                         exportselection=False, insertbackground=TEXT, font=(FONT, -16))
        field.pack(fill="x", ipady=8, pady=(6, 14))
        return field

    def enter(self):
        if self.desk:
            self.desk.show()
            return
        self.setup.pack(fill="both", expand=True)
        if self.handle_task:
            return
        if self.path.exists():
            body = self.card("Найдены локальные настройки",
                             "Проверка сверит владельца сессии с сохранённым аккаунтом. "
                             "Контакты и переписка загрузятся только по твоей команде.")
            Action(body, "Проверить и открыть", "lock", lambda: self.start(None),
                   primary=True, width=232).pack(anchor="w")
            tk.Label(body, text="Для новой сессии сначала сохрани резервную копию .env "
                     "в защищённом месте и перемести оригинал из папки приложения.",
                     fg=MUTED, bg=SURFACE, wraplength=500, justify="left").pack(anchor="w", pady=(18, 0))
            return
        body = self.card("Вход по QR-коду", "Код из сообщения не потребуется. Введи данные своего "
                         "приложения с my.telegram.org → API development tools.")
        fields = tk.Frame(body, bg=SURFACE)
        fields.pack(fill="x")
        left = tk.Frame(fields, bg=SURFACE, width=132, height=86)
        left.pack(side="left", anchor="n", padx=(0, 15))
        left.pack_propagate(False)
        right = tk.Frame(fields, bg=SURFACE)
        right.pack(side="left", anchor="n", expand=True, fill="x")
        api_id = self.field(left, "API ID")
        api_hash = self.field(right, "API hash", True)
        row = tk.Frame(body, bg=SURFACE)
        row.pack(fill="x", pady=(4, 12))
        tk.Label(row, text="Соединение", bg=SURFACE, fg=TEXT).pack(side="left", padx=(0, 14))
        route = ttk.Combobox(row, state="readonly", values=("IPv6", "IPv4"),
                             width=10, style="Sherlock.TCombobox")
        route.current(0)
        route.pack(side="left")
        accepted = tk.BooleanVar(master=self.page)
        tk.Checkbutton(body, text="Старая скомпрометированная сессия отозвана",
                       variable=accepted, bg=SURFACE, fg=TEXT, activebackground=SURFACE,
                       activeforeground=TEXT, selectcolor=INPUT).pack(anchor="w", pady=(0, 10))
        error = tk.Label(body, text="", bg=SURFACE, fg=WARN, wraplength=510)

        def submit():
            try:
                pair = credentials(api_id.get().strip(), api_hash.get().strip())
                if not accepted.get():
                    raise LoginProblem("Сначала отзови старую сессию в Telegram → Устройства.")
            except LoginProblem as exc:
                error.configure(text=str(exc))
                return
            self.start((*pair, route.get() == "IPv6"))

        Action(body, "Показать QR-код", "telegram", submit, primary=True, width=203).pack(anchor="w")
        error.pack(anchor="w", pady=(7, 0))
        tk.Label(self.inner, text="После входа ключи и сессия сохранятся в локальном файле .env "
                 "без шифрования. Не пересылай этот файл и QR-код. Перед отправкой нужно подтвердить текст и адресата.",
                 bg=BACKGROUND, fg=MUTED, wraplength=550, justify="left",
                 font=(FONT, -13)).pack(anchor="w", padx=30, pady=17)

    def start(self, setup):
        if self.handle_task or self.app.closing:
            return
        self.attempt += 1
        self.answers = queue.Queue(maxsize=1)
        self.waiting()
        self.handle_task = self.app.tasks.start("telegram", telegram_worker, self.path, setup,
                                                self.app.events, self.attempt, self.answers)

    def waiting(self):
        body = self.card("Подключаюсь…", "Оставь эту страницу открытой до окончания проверки.")
        self.cancel_button(body)

    def cancel_button(self, parent):
        def cancel():
            self.leave()
            self.enter()
        Action(parent, "Отмена", "close", cancel, plain=True, width=120).pack(anchor="w")

    def handle(self, attempt, state, *payload):
        if attempt != self.attempt or self.app.closing:
            return
        if state == "scan":
            self.draw_qr(*payload)
        elif state == "password":
            body = self.card("Двухэтапная защита", "Telegram запрашивает облачный пароль. "
                             "Он используется только для этого входа.")
            field = self.field(body, "Пароль", True)

            def submit(_=None):
                if field.get():
                    self.answers.put_nowait(field.get())
                    field.delete(0, "end")
                    self.waiting()
            field.bind("<Return>", submit)
            field.focus_set()
            Action(body, "Подтвердить", "lock", submit, primary=True, width=175).pack(anchor="w")
            self.cancel_button(body)
        else:
            self.handle_task = self.answers = None
            if state == "success":
                self.attempt += 1
                self.reset()
                self.setup.pack_forget()
                self.desk = Messages(self, payload[0])
            else:
                body = self.card("Вход не завершён", payload[0])
                Action(body, "К настройке", "settings", self.enter, primary=True, width=175).pack(anchor="w")

    def draw_qr(self, matrix, deadline):
        body = self.card("Сканируй QR на телефоне", "Telegram → Настройки → Устройства → Подключить устройство")
        row = tk.Frame(body, bg=SURFACE)
        row.pack(fill="x")
        scale = max(1, 260 // len(matrix))
        size = scale * len(matrix)
        qr = tk.Canvas(row, width=size, height=size, bg="white", bd=0, highlightthickness=0)
        qr.pack(side="left")
        for y, line in enumerate(matrix):
            for x, black in enumerate(line):
                if black:
                    qr.create_rectangle(x*scale, y*scale, (x+1)*scale, (y+1)*scale, fill="black", width=0)
        side = tk.Frame(row, bg=SURFACE)
        side.pack(side="left", padx=20)
        counter = tk.Label(side, bg=SURFACE, fg=ACCENT, font=(FONT, -16, "bold"))
        counter.pack(anchor="w")
        tk.Label(side, text="Не отправляй этот QR другим людям.", wraplength=200,
                 bg=SURFACE, fg=MUTED, justify="left").pack(anchor="w", pady=12)
        self.cancel_button(side)

        def tick():
            seconds = math.ceil(deadline - time.monotonic())
            if seconds <= 0:
                qr.delete("all")
                counter.configure(text="Обновляю QR…")
                self.timer = None
            else:
                counter.configure(text=f"Действует ещё {seconds} с")
                self.timer = self.page.after(250, tick)
        tick()
