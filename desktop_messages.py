"""Owner-operated Telegram desk. No polling of chats, background replies or commands."""
import tkinter as tk
from tkinter import ttk, messagebox

from desktop_theme import (
    ACCENT, BACKGROUND as BG, FONT, INPUT, ACTIVE, MUTED, SUCCESS, SURFACE, TEXT,
    TONES, WARN, Action, icon, panel, text_view,
)
from draft_queue import MAX_REPLY_LENGTH
from telegram_login import LoginProblem
from telegram_workspace import Workspace, network_worker, username
from telegram_writing import writing_worker


def label(parent, text, size=14, color=TEXT, bold=False, **options):
    return tk.Label(parent, text=text, bg=parent.cget("bg"), fg=color,
                    font=(FONT, -size, "bold" if bold else "normal"), **options)


def popup(root, title, size):
    window = tk.Toplevel(root, bg=BG, padx=20, pady=16)
    window.title(title)
    window.transient(root)
    window.geometry(size)
    window.bind("<Escape>", lambda _: window.destroy())
    window.grab_set()
    return window


def review(root, title, recipient, text, action):
    """The destructive action is never the default. Show the complete plain text."""
    dialog = popup(root, title, "500x390")
    label(dialog, title, 21, bold=True).pack(anchor="w")
    label(dialog, recipient, 14, ACCENT, justify="left", wraplength=435).pack(anchor="w", pady=12)
    buttons = tk.Frame(dialog, bg=BG)
    buttons.pack(side="bottom", fill="x", pady=(14, 0))
    accepted = False

    def confirm():
        nonlocal accepted
        accepted = True
        dialog.destroy()

    Action(buttons, action, None, confirm, primary=True, width=175).pack(side="right")
    cancel = Action(buttons, "Отмена", None, dialog.destroy, width=120)
    cancel.pack(side="left")
    frame, field = text_view(dialog, wrap="word", bg=SURFACE, fg=TEXT, relief="flat",
                             font=(FONT, -15), padx=14, pady=14)
    frame.pack(fill="both", expand=True)
    field.insert("1.0", text)
    field.configure(state="disabled")
    cancel.focus_set()
    root.wait_window(dialog)
    return accepted


class Messages:
    def __init__(self, page, owner):
        self.parent = page
        self.app = page.app
        self.book = Workspace(owner)
        self.key = owner
        self.pending = None
        self.instance = object()
        self.serial = 0
        self.handle = None
        self.timer = None
        self.snapshot = None
        self.frame = tk.Frame(page.page, bg=BG, padx=24, pady=15)
        self.build()
        self.select(owner)
        self.show()

    def build(self):
        head = tk.Frame(self.frame, bg=BG)
        head.pack(fill="x", pady=(0, 12))
        label(head, "Telegram", 25, bold=True).pack(side="left")
        label(head, "   ●  Сессия проверена", 13, SUCCESS).pack(side="left", padx=8)
        Action(head, "Закрыть раздел", "close", self.exit, plain=True, width=170,
               height=34).pack(side="right")
        self.status = label(self.frame, "", 13, MUTED, anchor="w", justify="left", wraplength=590)
        self.status.pack(side="bottom", fill="x", pady=(9, 0))
        find = tk.Frame(self.frame, bg=BG)
        find.pack(fill="x", pady=(0, 12))
        self.search = tk.Entry(find, bg=INPUT, fg=TEXT, relief="flat", insertbackground=TEXT,
                               width=14, font=(FONT, -14))
        self.search.pack(side="left", fill="x", expand=True, ipady=7)
        hint = label(self.search, "Поиск по @username", 13, MUTED, cursor="xterm")
        hint.place(x=7, rely=.5, anchor="w")
        hint.bind("<Button-1>", lambda _: self.search.focus_set())
        self.search.bind("<FocusIn>", lambda _: hint.place_forget())
        self.search.bind("<FocusOut>", lambda _: None if self.search.get() else
                         hint.place(x=7, rely=.5, anchor="w"))
        self.search.bind("<Return>", lambda _: self.lookup())
        self.controls = []

        def button(parent, caption, symbol, command, width, **options):
            item = Action(parent, caption, symbol, command, width=width, height=36, **options)
            self.controls.append(item)
            return item

        button(find, "Найти", "search", self.lookup, 109).pack(side="left", padx=8)
        button(find, "Мои контакты", "plus", lambda: self.run("contacts"), 158).pack(side="left")
        top = tk.Frame(self.frame, bg=BG)
        top.pack(fill="x", pady=(0, 10))
        self.picker = ttk.Combobox(top, state="readonly", style="Sherlock.TCombobox", width=16)
        self.picker.pack(side="left", fill="x", expand=True)
        self.picker.bind("<<ComboboxSelected>>", self.pick)
        self.revoke_button = button(top, "Убрать", None, self.revoke, 85, plain=True)

        button(top, "Открыть 5 последних", "history", self.read, 210).pack(side="right")
        draft, inside = panel(self.frame, pad=13)
        draft.pack(fill="x", side="bottom", pady=(11, 0))
        caption = tk.Frame(inside, bg=SURFACE)
        caption.pack(fill="x")
        label(caption, "Черновик", 14, bold=True).pack(side="left")
        label(caption, "   ·   в памяти на 30 минут", 12, MUTED).pack(side="left")
        self.count = label(caption, "", 12, MUTED)
        self.count.pack(side="right")
        self.editor = tk.Text(inside, bg=SURFACE, fg=TEXT, insertbackground=TEXT, height=3,
                              relief="flat", highlightthickness=0, wrap="word", font=(FONT, -15),
                              padx=2, pady=4)
        self.editor.pack(fill="x", pady=(5, 9))
        self.editor.bind("<<Modified>>", self.edited)
        bar = tk.Frame(inside, bg=SURFACE)
        bar.pack(fill="x")
        button(bar, "Улучшить с ИИ", "bolt", self.improve, 165, tint=1).pack(side="left")
        button(bar, "Очистить", None, self.discard, 98, plain=True).pack(side="left", padx=5)
        button(bar, "Проверить и отправить", "telegram", self.send, 235,
               primary=True).pack(side="right")
        frame, self.history = text_view(self.frame, bg=SURFACE, fg=TEXT, wrap="word",
                                        font=(FONT, -14), height=3, relief="flat",
                                        padx=15, pady=10, spacing2=3)
        frame.pack(fill="both", expand=True)
        self.empty = tk.Frame(frame, bg=SURFACE)
        badge = tk.Canvas(self.empty, width=44, height=44, bg=SURFACE, highlightthickness=0)
        badge.create_oval(0, 0, 44, 44, fill=ACTIVE, outline="")
        badge.create_image(22, 22, image=icon(badge, "telegram", 1))
        badge.pack()
        self.headline = label(self.empty, "", 17, bold=True)
        self.headline.pack(pady=(8, 3))
        label(self.empty, "Напиши свой текст или открой последние сообщения.\n"
              "Входящие сообщения не передаются модели.", 13, MUTED).pack()
        self.history.tag_configure("out", foreground=ACCENT, font=(FONT, -13, "bold"))
        self.history.tag_configure("in", foreground=SUCCESS, font=(FONT, -13, "bold"))
        self.history.tag_configure("hint", foreground=MUTED, spacing1=5)

    def notice(self, value, color=MUTED):
        self.status.configure(text=value, fg=color)

    def show(self):
        self.frame.pack(fill="both", expand=True)
        if not self.timer:
            self.expire()

    def hide(self):
        self.frame.pack_forget()
        self.display()
        if not self.pending and self.status.cget("fg") == MUTED:
            self.notice("История скрыта. Открой сообщения для просмотра.")
        if self.handle and self.pending != "send":
            self.handle.cancel()
            self.serial += 1
            self.snapshot = None
            self.busy(None)
            self.notice("Запрос прерван. При необходимости повтори его.")

    def exit(self):
        if self.pending == "send":
            self.notice("Дождись результата отправки.", WARN)
            return
        if not self.confirm_close():
            return
        self.destroy()
        self.parent.desk = None
        self.parent.enter()

    def confirm_close(self):
        return not any(self.book.draft(k) for k in self.book.people) or messagebox.askyesno(
            "Локальные черновики", "Закрыть раздел и удалить неотправленные черновики?",
            default="no", parent=self.app.root)

    def destroy(self):
        self.hide()
        if self.timer:
            self.frame.after_cancel(self.timer)
        self.book.queue.clear()
        self.book.people.clear()
        self.book.ids.clear()
        self.frame.destroy()

    def expire(self):
        if not self.pending and self.key in self.book.ids and not self.book.draft(self.key):
            self.book.discard(self.key)
            self.replace("")
            self.notice("Время хранения черновика истекло.", WARN)
        self.timer = self.frame.after(1000, self.expire)

    def display(self, lines=None):
        pane = self.history
        pane.configure(state="normal")
        pane.delete("1.0", "end")
        self.empty.place_forget()
        if lines is None:
            self.headline.configure(text="Отправь заметку себе" if self.key == self.book.owner
                                    else "История не загружена")
            self.empty.place(relx=.5, rely=.5, anchor="center")
        elif not lines:
            pane.insert("end", "Нет доступных сообщений для просмотра.", "hint")
        else:
            for stamp, text, outgoing in lines:
                pane.insert("end", stamp + "\n", "out" if outgoing else "in")
                pane.insert("end", text + "\n\n")
        pane.configure(state="disabled")
        pane.see("end" if lines else "1.0")

    def replace(self, text):
        self.editor.delete("1.0", "end")
        self.editor.insert("1.0", text)
        self.editor.edit_modified(False)
        self.count.configure(text=f"{len(text)} / {MAX_REPLY_LENGTH}")

    def edited(self, _=None):
        if not self.editor.edit_modified():
            return
        self.editor.edit_modified(False)
        text = self.editor.get("1.0", "end-1c")
        if len(text) > MAX_REPLY_LENGTH:
            old = self.book.draft(self.key)
            self.replace(old.reply if old else "")
            self.notice("Слишком длинный текст. Вставь до 2500 символов.", WARN)
            return
        self.book.write(self.key, text)
        self.count.configure(text=f"{len(text)} / {MAX_REPLY_LENGTH}")

    def pick(self, _=None):
        self.edited()
        self.select(list(self.book.people)[self.picker.current()])

    def select(self, key):
        self.key = key
        self.picker.configure(values=[p.title for p in self.book.people.values()])
        self.picker.current(list(self.book.people).index(key))
        if key == self.book.owner:
            self.revoke_button.pack_forget()
        else:
            self.revoke_button.configure(state="normal")
            self.revoke_button.pack(side="left", padx=5)
        self.display()
        draft = self.book.draft(key)
        self.replace(draft.reply if draft else "")
        self.notice("Избранное видно только тебе. Здесь удобно проверить отправку."
                    if key == self.book.owner else "Доступ разрешён до выхода из раздела или удаления контакта.")

    def revoke(self):
        if self.pending or self.key == self.book.owner:
            return
        if messagebox.askyesno("Убрать контакт?", "Удалить разрешение и локальный черновик? "
                               "Контакт в Telegram сохранится.", default="no", parent=self.app.root):
            self.book.revoke(self.key)
            self.select(self.book.owner)

    def discard(self):
        if not self.pending and self.editor.get("1.0", "end-1c") and messagebox.askyesno(
                "Очистить черновик?", "Удалить текст для текущего адресата?",
                parent=self.app.root, default="no"):
            self.book.discard(self.key)
            self.replace("")
            self.notice("Черновик удалён.")

    def lookup(self):
        try:
            self.run("lookup", username(self.search.get()))
        except LoginProblem as exc:
            self.notice(str(exc), WARN)

    def allow(self, item):
        if item.user_id in self.book.people:
            self.select(item.user_id)
            return
        if not messagebox.askyesno("Разрешить контакт?", f"{item.title}\n\n"
                                    "Разрешить работу с этим личным чатом до закрытия раздела? "
                                    "История откроется только по отдельной команде.",
                                    default="no", parent=self.app.root):
            self.notice("Доступ не предоставлен.")
            return
        try:
            self.book.allow(item)
            self.select(item.user_id)
            self.search.delete(0, "end")
        except LoginProblem as exc:
            self.notice(str(exc), WARN)

    def choose(self, contacts):
        if not contacts:
            self.notice("Нет доступных контактов. Попробуй поиск по @username.")
            return
        window = popup(self.app.root, "Контакты Telegram", "490x430")
        label(window, "Выбери собеседника", 20, bold=True).pack(anchor="w")
        query = tk.Entry(window, bg=INPUT, fg=TEXT, insertbackground=TEXT, relief="flat")
        query.pack(fill="x", ipady=7, pady=12)
        items = tk.Listbox(window, bg=SURFACE, fg=TEXT, bd=0, selectbackground=ACCENT,
                           selectforeground=BG, exportselection=False, highlightthickness=0)
        visible = []
        chosen = []

        def change(_=None):
            visible[:] = [p for p in contacts if query.get().casefold() in p.title.casefold()]
            items.delete(0, "end")
            for p in visible:
                items.insert("end", p.title)

        def pick(_=None):
            if items.curselection():
                chosen.append(visible[items.curselection()[0]])
                window.destroy()

        query.bind("<KeyRelease>", change)
        items.bind("<Double-1>", pick)
        items.bind("<Return>", pick)
        Action(window, "Выбрать", "plus", pick, primary=True).pack(side="bottom", pady=(12, 0))
        items.pack(fill="both", expand=True)
        change()
        query.focus_set()
        self.app.root.wait_window(window)
        self.notice("Список контактов закрыт.")
        if chosen:
            self.allow(chosen[0])

    def read(self):
        if self.key != self.book.owner and not messagebox.askyesno(
                "Открыть сообщения?", f"{self.book.people[self.key].title}\n\n"
                "Показать до пяти последних сообщений и отметить чат прочитанным до последнего из них?",
                default="no", parent=self.app.root):
            return
        self.run("history", (self.book.people[self.key], None))

    def improve(self):
        self.edited()
        draft = self.book.draft(self.key)
        if not draft:
            self.notice("Сначала напиши свой текст.", WARN)
            return
        if not messagebox.askyesno("Помощь с текстом", "Передать только твой черновик локальной Ollama? "
                                   "Не вставляй чужую переписку, пароли и коды.", default="no", parent=self.app.root):
            return
        model = self.app.model_choice.get()
        self.snapshot = draft
        self.run("rewrite", (draft.reply, getattr(self.app, "auto_model", "") if model == "Авто" else model,
                             TONES[self.app.tone.get()]))

    def send(self):
        if self.pending:
            return
        self.edited()
        target = self.book.people[self.key]
        draft = self.book.draft(self.key)
        if not draft:
            self.notice("Введи сообщение для отправки.", WARN)
            return
        if not review(self.app.root, "Отправить в Telegram?", target.title, draft.reply, "Отправить"):
            self.notice("Отправка отменена. Текст остался в редакторе.")
            return
        try:
            data = self.book.confirm(self.key, draft)
        except LoginProblem as exc:
            self.notice(str(exc), WARN)
            return
        self.snapshot = draft
        self.run("send", data)

    def busy(self, action):
        self.pending = action
        state = "disabled" if action else "normal"
        for control in self.controls:
            control.configure(state=state)
        self.editor.configure(state=state)
        self.picker.configure(state="disabled" if action else "readonly")
        self.search.configure(state=state)
        if not action:
            self.handle = None
            if self.key == self.book.owner:
                self.revoke_button.configure(state="disabled")

    def run(self, action, data=None):
        if self.pending or self.app.closing:
            return
        self.serial += 1
        self.busy(action)
        self.notice({"send": "Отправляю…", "history": "Загружаю сообщения…", "rewrite": "Готовлю вариант…",
                     "lookup": "Проверяю адрес…", "contacts": "Загружаю контакты…"}[action], ACCENT)
        args = (self.app.events, (self.instance, self.serial))
        try:
            if action == "rewrite":
                self.handle = self.app.tasks.start("telegram-writing", writing_worker, *data, *args)
            else:
                self.handle = self.app.tasks.start("telegram-request", network_worker, self.parent.path,
                                                   self.book.owner, action, data, *args)
        except RuntimeError:
            self.receive(args[-1], None, "Не удалось запустить операцию.")

    def receive(self, serial, result, error):
        if serial != (self.instance, self.serial) or not self.pending:
            return
        action, snapshot = self.pending, self.snapshot
        self.snapshot = None
        self.busy(None)
        if error:
            if action == "send":
                self.book.write(self.key, snapshot.reply)
            self.notice(error, WARN)
        elif action == "send":
            self.replace("")
            self.display()
            self.notice("Отправлено  ·  " + self.book.people[self.key].title, SUCCESS)
        elif action == "lookup":
            self.allow(result)
        elif action == "contacts":
            self.choose(result)
        elif action == "history":
            self.display(result)
            self.notice("Снимок переписки. Чтобы увидеть новые сообщения, открой их ещё раз.")
        elif action == "rewrite":
            if self.book.draft(self.key) == snapshot and review(
                    self.app.root, "Предложение модели", "Заменить текст черновика?", result, "Заменить"):
                if self.book.draft(self.key) == snapshot:
                    self.book.write(self.key, result)
                    self.replace(result)
                    self.notice("Черновик обновлён. Сообщение не отправлено.", SUCCESS)
                    return
            self.notice("Вариант не применён.")
