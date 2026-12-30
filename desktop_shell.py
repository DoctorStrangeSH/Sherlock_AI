"""Navigation, start screen and conversation surface for the native desktop."""
import tkinter as tk
from tkinter import messagebox, ttk

from desktop_theme import (
    ACCENT, ASSETS, BACKGROUND, FONT, INPUT, LINE, MUTED, SIDEBAR, SUCCESS,
    SURFACE, TEXT, Action, configure_theme, icon, panel,
)

NAV_WIDTH = 215
COMPACT_WIDTH = 64
NAV_ITEMS = (
    ("chat", "Чат"), ("history", "История"), ("day", "Мой день"),
    ("tasks", "Задачи"), ("notes", "Заметки"), ("memory", "Память"),
    ("tools", "Файлы"), ("telegram", "Telegram"), ("settings", "Настройки"),
)
DEFAULT_HINT = "Ctrl + Enter   отправить       ·       Enter   новая строка"


class DesktopShell:
    def build_shell(self):
        configure_theme(self.root)
        nav = self.navigation = tk.Frame(self.root, bg=SIDEBAR, width=NAV_WIDTH)
        nav.pack(side="left", fill="y")
        nav.pack_propagate(False)
        tk.Frame(self.root, bg=LINE, width=1).pack(side="left", fill="y")
        self.content_area = tk.Frame(self.root, bg=BACKGROUND)
        self.content_area.pack(side="left", fill="both", expand=True)
        self.mark = tk.PhotoImage(file=ASSETS / "mark.png")
        self.root.iconphoto(True, self.mark)
        self.brand = tk.Label(nav, image=self.mark, text="  Sherlock AI", compound="left",
                              bg=SIDEBAR, fg=TEXT, font=(FONT, -19, "bold"))
        self.brand.pack(pady=(17, 18))
        self.new_chat = Action(nav, "Новый чат", "plus", self.start_chat, primary=True)
        self.new_chat.pack(fill="x", padx=12, pady=(0, 15))
        self.nav_buttons = {}
        self.nav_headers = []
        self.nav_compact = None
        for key, name in NAV_ITEMS:
            if key in ("day", "telegram"):
                label = tk.Label(nav, bg=SIDEBAR, fg="#888ca6", font=(FONT, -11, "bold"),
                                 text="ПРОСТРАНСТВО" if key == "day" else "ПОДКЛЮЧЕНИЯ")
                self.nav_headers.append(label)
                label.pack(anchor="w", padx=24, pady=(20, 6))
            action = Action(nav, name, key, lambda page=key: self.show_page(page),
                            plain=True, align="left", height=39)
            action.selected = key == "chat"
            action.pack(side="bottom" if key == "settings" else "top",
                        fill="x", padx=10, pady=(1, 15 if key == "settings" else 1))
            self.nav_buttons[key] = action
        self.chat_page = tk.Frame(self.content_area, bg=BACKGROUND)
        self.chat_page.pack(fill="both", expand=True)

    def update_navigation_layout(self, width):
        compact = width < 940 or 1 < self.root.winfo_height() < 646
        if self.nav_compact == compact:
            return
        self.nav_compact = compact
        self.navigation.configure(width=COMPACT_WIDTH if compact else NAV_WIDTH)
        self.brand.configure(text="" if compact else "  Sherlock AI")
        self.brand.pack_configure(pady=5 if compact else (17, 18))
        self.new_chat.pack_configure(pady=(0, 4 if compact else 15))
        for label in self.nav_headers:
            label.configure(text="" if compact else "ПРОСТРАНСТВО" if label == self.nav_headers[0] else "ПОДКЛЮЧЕНИЯ",
                            font=(FONT, -1 if compact else -11, "bold"))
            label.pack_configure(pady=0 if compact else (20, 6))
        for action in (*self.nav_buttons.values(), self.new_chat):
            action.compact = compact
            action.configure(height=33 if compact else 40)
            action.draw()

    def on_window_resize(self, event):
        if event.widget is self.root:
            self.update_navigation_layout(event.width)

    def on_mouse_wheel(self, event):
        if isinstance(event.widget, (tk.Text, tk.Listbox, ttk.Treeview, ttk.Combobox)):
            return
        canvas = self.scroll_regions.get(self.current_page)
        if canvas and str(event.widget).startswith(str(canvas)) and canvas.yview() != (0.0, 1.0):
            delta = getattr(event, "delta", 0)
            up = event.num == 4 or (isinstance(delta, int) and delta > 0)
            canvas.yview_scroll(-1 if up else 1, "units")
            return "break"

    def start_chat(self):
        self.show_page("chat")
        if self.busy:
            self.status.configure(text="Сначала останови генерацию.")
            return
        if (self.chat.get("1.0", "end-1c").strip() or self.input.get("1.0", "end-1c").strip()):
            if not messagebox.askyesno("Новый чат", "Очистить текущий чат и поле ввода? "
                                       "Несохранённые сообщения будут потеряны.", parent=self.root):
                return
        self.clear()
        self.input.delete("1.0", "end")
        self.input.edit_reset()
        self.input.focus_set()

    def build_chat(self):
        bar = tk.Frame(self.chat_page, bg=BACKGROUND)
        bar.pack(fill="x", padx=26, pady=14)
        tk.Label(bar, text="Чат", font=(FONT, -18, "bold"), bg=BACKGROUND, fg=TEXT).pack(side="left")
        tk.Frame(bar, bg=LINE, width=1, height=19).pack(side="left", padx=16)
        self.chat_model_status = tk.Button(bar, text="Проверяю Ollama…", relief="flat",
                                           bg=BACKGROUND, fg=MUTED, font=(FONT, -13),
                                           command=lambda: self.show_page("settings"))
        self.chat_model_status.pack(side="left")
        self.save_chat = Action(bar, "Сохранить диалог", "save", self.save_conversation,
                                width=178, height=36, plain=True)
        self.save_chat.pack(side="right")
        tk.Frame(self.chat_page, bg=LINE, height=1).pack(fill="x")
        self.stage = tk.Frame(self.chat_page, bg=BACKGROUND)
        self.stage.pack(fill="both", expand=True)
        self.stack = tk.Frame(self.stage, bg=BACKGROUND)
        self.welcome = tk.Frame(self.stack, bg=BACKGROUND)
        self.orbit = tk.PhotoImage(file=ASSETS / "orbit.png")
        self.small_orbit = self.orbit.subsample(2)
        self.art = tk.Label(self.welcome, image=self.orbit, bg=BACKGROUND, bd=0)
        self.art.pack()
        self.greeting = tk.Label(self.welcome, text="Чем могу помочь?", fg=TEXT, bg=BACKGROUND,
                                 font=(FONT, -34, "bold"))
        self.greeting.pack(pady=(2, 27))

        self.transcript = tk.Frame(self.stack, bg=BACKGROUND)
        self.chat = tk.Text(self.transcript, wrap="word", bg=BACKGROUND, fg=TEXT,
                            font=(FONT, -16), relief="flat", bd=0, padx=15, pady=14,
                            state="disabled", spacing2=5, highlightthickness=0)
        scroll = ttk.Scrollbar(self.transcript, command=self.chat.yview)
        scroll.pack(side="right", fill="y")
        self.chat.configure(yscrollcommand=scroll.set)
        self.chat.pack(fill="both", expand=True)
        for tag, color in (("user", ACCENT), ("assistant", SUCCESS), ("system", MUTED)):
            self.chat.tag_configure(tag, foreground=color, font=(FONT, -14, "bold"),
                                    spacing1=12, spacing3=7)

        self.composer, body = panel(self.stack, border="#514966", pad=16, radius=23)
        self.input = tk.Text(body, height=2, bg=SURFACE, fg=TEXT, insertbackground=TEXT,
                             wrap="word", relief="flat", bd=0, highlightthickness=0,
                             font=(FONT, -16), padx=4, pady=2, undo=True)
        self.input.pack(fill="x")
        self.input.bind("<Control-Return>", self.send_event)
        placeholder = tk.Label(self.input, text="Напиши Шерлоку…", fg=MUTED, bg=SURFACE,
                               cursor="xterm", font=(FONT, -16))
        placeholder.bind("<Button-1>", lambda _: self.input.focus_set())

        def update_placeholder(_=None):
            if self.input.get("1.0", "end-1c"):
                placeholder.place_forget()
            else:
                placeholder.place(x=2, y=0)
            self.input.edit_modified(False)
        self.input.bind("<<Modified>>", update_placeholder)
        update_placeholder()
        row = tk.Frame(body, bg=SURFACE)
        row.pack(fill="x", pady=(12, 0))
        self.send_button = Action(row, "", "up", self.send, primary=True, width=40)
        self.stop_button = Action(row, "", "stop", self.stop_generation, primary=True, width=40)
        self.send_button.pack(side="right")
        self.stop_button.configure(state="disabled")
        self.mode_button = tk.Button(row, textvariable=self.performance, image=icon(row, "bolt", 1),
                                     compound="left", bg=SURFACE, fg=TEXT, relief="flat",
                                     font=(FONT, -13), command=self.choose_mode, padx=4)
        self.mode_button.pack(side="left")
        self.activity = tk.Label(row, text="", bg=SURFACE, fg=MUTED, font=(FONT, -12))
        self.activity.pack(side="right", padx=8)
        self.suggestions = tk.Frame(self.stack, bg=BACKGROUND)
        options = [("План на день", "day", 4, lambda: self.show_page("day")),
                   ("Новая задача", "tasks", 1, self.quick_task),
                   ("Разобрать файл", "tools", 3, self.quick_file)]
        for idx, (label, symbol, tint, cmd) in enumerate(options):
            self.suggestions.columnconfigure(idx, weight=1, uniform="choice")
            action = Action(self.suggestions, label, symbol, cmd, tint=tint, height=49)
            action.grid(row=0, column=idx, sticky="ew", padx=(0 if idx == 0 else 6, 0 if idx == 2 else 6))
        self.status = tk.Label(self.stack, text=DEFAULT_HINT, fg=MUTED, bg=BACKGROUND,
                               font=(FONT, -12), wraplength=560)
        self.stage.bind("<Configure>", self.layout_chat)
        self.welcoming = None
        self.set_start_screen(True)

    def quick_task(self):
        self.show_page("tasks")
        self.workspace_panel.quick_task_title.focus_set()

    def quick_file(self):
        self.show_page("tools")
        self.open_local_file()

    def choose_mode(self):
        menu = tk.Menu(self.mode_button, tearoff=False, bg=INPUT, fg=TEXT,
                       activebackground=ACCENT, activeforeground=BACKGROUND)
        for name in self.performance_picker["values"]:
            menu.add_radiobutton(label=name, variable=self.performance, value=name,
                                 command=self.save_model_choice)
        if hasattr(self, "_mode_menu"):
            self._mode_menu.destroy()
        self._mode_menu = menu
        menu.tk_popup(self.mode_button.winfo_rootx(), self.mode_button.winfo_rooty())

    def set_start_screen(self, welcome):
        if self.welcoming == welcome:
            return
        self.welcoming = welcome
        for widget in (self.welcome, self.composer, self.suggestions, self.transcript, self.status):
            widget.pack_forget()
        if welcome:
            self.welcome.pack(fill="x")
            self.composer.pack(fill="x")
            self.suggestions.pack(fill="x", pady=(14, 0))
            self.status.pack(pady=(18, 8))
        else:
            self.status.pack(side="bottom", pady=12)
            self.composer.pack(side="bottom", fill="x")
            self.transcript.pack(fill="both", expand=True, pady=10)
        self.layout_chat()

    def layout_chat(self, _=None):
        h, w = self.stage.winfo_height(), self.stage.winfo_width()
        width = min(730 if self.welcoming else 880, max(1, w-56))
        self.stack.place(relx=.5, rely=.5, anchor="center", width=width,
                         height="" if self.welcoming else h)
        short = h < 570
        self.art.configure(image=self.small_orbit if short else self.orbit, height=1 if h < 415 else 108 if short else 216)
        self.greeting.configure(font=(FONT, -25 if short else -34, "bold"))
        self.greeting.pack_configure(pady=(2, 14 if short else 27))
        self.status.configure(wraplength=width)
        self.save_chat.compact = w < 580
        self.save_chat.configure(width=40 if w < 580 else 178)
        self.save_chat.draw()

    def set_generating(self, busy):
        self.busy = busy
        self.send_button.pack_forget()
        self.stop_button.pack_forget()
        self.send_button.configure(state="disabled" if busy else "normal")
        self.stop_button.configure(state="normal" if busy else "disabled")
        (self.stop_button if busy else self.send_button).pack(side="right", before=self.mode_button)
