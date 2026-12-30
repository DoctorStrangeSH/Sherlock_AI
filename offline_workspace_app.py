"""Simple offline tasks/notes window shared by standalone and desktop launch."""
import tkinter as tk
from datetime import date, timedelta
from tkinter import messagebox, simpledialog, ttk

from offline_workspace import OfflineWorkspace
from task_overview import task_bucket
from desktop_settings import workspace_window_metrics

from desktop_theme import (
    BACKGROUND as BG, SURFACE as PANEL, TEXT as FG, INPUT, MUTED, ACCENT, FONT,
    Action, configure_theme, icon,
)
from desktop_projects import ProjectDialogs

SECTIONS = (
    ("Задачи", "Планируй сроки и отслеживай задачи по проектам."),
    ("Заметки", "Личные записи хранятся на компьютере. Открой запись двойным щелчком."),
    ("Память", "Шерлок учитывает эти факты в ответах. Ты решаешь, что сохранить."),
    ("История", "Здесь доступны диалоги, сохранённые вручную в чате."),
)


class WorkspaceWindow(ProjectDialogs):
    def __init__(self, window, initial_tab=0, embedded=False, on_open_conversation=None):
        self.window = window
        self.store = OfflineWorkspace()
        self.embedded = embedded
        self.on_open_conversation = on_open_conversation
        if not embedded:
            window.title("Sherlock AI — личное пространство")
            initial_size, minimum_size = workspace_window_metrics(
                window.winfo_screenwidth(), window.winfo_screenheight(),
            )
            window.geometry(f"{initial_size[0]}x{initial_size[1]}")
            window.minsize(*minimum_size)
            window.protocol("WM_DELETE_WINDOW", self.close)
        window.configure(bg=BG)
        if not embedded:
            configure_theme(window)
        self.title = tk.Label(window, text=SECTIONS[0][0], font=(FONT, -27, "bold"), bg=BG, fg=FG)
        self.caption = tk.Label(window, text=SECTIONS[0][1], font=(FONT, -14), bg=BG, fg=MUTED)
        if embedded:
            self.title.pack(anchor="w", padx=28, pady=(24, 4))
            self.caption.pack(anchor="w", padx=28, pady=(0, 15))
        self.status = tk.Label(window, text="", bg=BG, fg=MUTED, font=(FONT, -12))
        self.status.pack(side="bottom", anchor="w", padx=28, pady=(0, 12))
        tabs = self.tabs = ttk.Notebook(window, style="Embedded.TNotebook" if embedded else "Sherlock.TNotebook")
        tabs.pack(fill="both", expand=True, padx=18 if embedded else 6, pady=(0, 5))
        self.task_frame = ttk.Frame(tabs, style="Sherlock.TFrame")
        self.note_frame = ttk.Frame(tabs, style="Sherlock.TFrame")
        self.memory_frame = ttk.Frame(tabs, style="Sherlock.TFrame")
        self.history_frame = ttk.Frame(tabs, style="Sherlock.TFrame")
        tabs.add(self.task_frame, text="Задачи")
        tabs.add(self.note_frame, text="Заметки")
        tabs.add(self.memory_frame, text="Память")
        tabs.add(self.history_frame, text="История")
        tabs.select(initial_tab if initial_tab in (0, 1, 2, 3) else 0)
        self.build_tasks()
        self.build_editor("note")
        self.build_editor("memory")
        self.history_search = self._search_bar(self.history_frame, "Поиск по названию")
        self.history_search.trace_add("write", lambda *_args: self.refresh())
        self.history_empty = tk.Label(self.history_frame, bg=PANEL, fg=MUTED, padx=14, pady=12)
        self._controls(self.history_frame, (("Открыть", self.open_conversation),
                                            ("Удалить", self.delete_conversation)))
        self.conversations = self._table(self.history_frame, ("Название", "Дата"), (450, 160))
        self.conversations.bind("<Double-1>", lambda _event: self.open_conversation())
        self.select_tab(initial_tab)
        if not embedded:
            tabs.bind("<<NotebookTabChanged>>", lambda _: self.refresh())

    def build_tasks(self):
        quick_task = tk.Frame(self.task_frame, bg=BG)
        quick_task.pack(fill="x", padx=10, pady=(4, 12))
        Action(quick_task, "Добавить", "plus", self.add_quick_task, primary=True,
               width=137).pack(side="right", padx=(10, 0))
        self.quick_task_title = tk.Entry(quick_task, bg=INPUT, fg=FG, insertbackground=FG,
                                         relief="flat", font=(FONT, -15))
        self.quick_task_title.pack(side="left", fill="x", expand=True, ipady=9)
        self.quick_task_title.bind("<Return>", self.add_quick_task)
        self._placeholder(self.quick_task_title, "Название новой задачи")
        bar = tk.Frame(self.task_frame, bg=BG)
        bar.pack(fill="x", padx=10, pady=(0, 12))
        actions = (("Изменить", self.edit_task_details), ("Выполнено", self.complete_task),
                   ("Вернуть", self.restore_task), ("Проекты", self.open_project_overview))
        for label, callback in actions:
            Action(bar, label, None, callback, width=106, height=35).pack(side="left", padx=(0, 6))
        more = tk.Menubutton(bar, text="Ещё  ▾", bg=INPUT, fg=FG, padx=12, pady=7,
                             activebackground=PANEL, activeforeground=FG, cursor="hand2", takefocus=True)
        menu = tk.Menu(more, tearoff=False, bg=INPUT, fg=FG, activebackground=ACCENT, activeforeground=BG)
        for label, callback in (("Добавить с параметрами", self.add_task),
                                ("Длительность", self.edit_task_estimate),
                                ("Архив задач", self.open_task_archive),
                                ("Отменить удаление", self.undo_delete_task),
                                ("Удалить", self.delete_task)):
            menu.add_command(label=label, command=callback)
        more.configure(menu=menu)
        more.pack(side="left")
        filters = tk.Frame(self.task_frame, bg=BG)
        filters.pack(fill="x", padx=10, pady=(0, 4))
        tk.Label(filters, text="Показывать:", bg=BG, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left", padx=(0, 8))
        self.task_filter = tk.StringVar(value="Открытые")
        self.task_filter_picker = ttk.Combobox(
            filters, textvariable=self.task_filter, state="readonly",
            values=("Открытые", "Сегодня", "Просроченные", "Выполненные", "Все"),
            width=17, style="Sherlock.TCombobox",
        )
        self.task_filter_picker.pack(side="left")
        self.task_filter_picker.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        self.project_filter = tk.StringVar(value="Все проекты")
        self.project_filter_picker = ttk.Combobox(
            filters, textvariable=self.project_filter, state="readonly",
            values=("Все проекты", "Без проекта"), width=17, style="Sherlock.TCombobox",
        )
        self.project_filter_picker.pack(side="left", padx=(10, 0))
        self.project_filter_picker.bind("<<ComboboxSelected>>", lambda _event: self.refresh())
        self.task_search = self._search_bar(self.task_frame, "Поиск по названию задачи…")
        self.task_search.trace_add("write", lambda *_args: self.refresh())
        self.task_count_label = tk.Label(filters, text="", bg=BG, fg=MUTED,
                                         font=("Segoe UI", 9))
        self.task_count_label.pack(side="right")
        self.tasks_hint = tk.Label(
            self.task_frame, text="Создай первую задачу, чтобы начать планировать день.",
            bg=PANEL, fg=MUTED, anchor="w", padx=14, pady=12,
            font=("Segoe UI", 10),
        )
        self.tasks_hint.pack(fill="x", padx=10, pady=(0, 3))
        self.tasks = self._table(self.task_frame, ("Состояние", "Задача", "Приоритет", "Срок", "Оценка"), (108, 120, 103, 96, 77))
        self.tasks.bind("<Configure>", self._fit_task_columns)
        self.tasks.tag_configure("overdue", foreground="#ffb0a5")
        self.tasks.tag_configure("today", foreground="#ffd38a")
        self.tasks.tag_configure("done", foreground="#98e7c9")
        self.tasks.tag_configure("high", foreground="#f8c978")
        self.tasks.bind("<Double-1>", lambda _event: self.edit_task_details())
        self.tasks.bind("<space>", self.toggle_task_shortcut)

    def _fit_task_columns(self, event):
        # Keep the title flexible. On narrow screens the other columns must fit too.
        widths = (108, 103, 96, 77) if event.width < 710 else (135, 119, 123, 92)
        for column, width in zip(("Состояние", "Приоритет", "Срок", "Оценка"), widths):
            if self.tasks.column(column, "width") != width:
                self.tasks.column(column, width=width)

    def build_editor(self, kind):
        note = kind == "note"
        frame = self.note_frame if note else self.memory_frame
        listing = tk.Frame(frame, bg=BG)
        listing.place(x=0, y=0, relwidth=.43, relheight=1)
        writing = tk.Frame(frame, bg=BG)
        writing.place(relx=.43, relwidth=.57, relheight=1)
        query = self._search_bar(listing, "Поиск по заметкам" if note else "Поиск по памяти")
        query.trace_add("write", lambda *_args: self.refresh())
        empty = tk.Label(listing, bg=PANEL, fg=MUTED, wraplength=200, justify="left", padx=12, pady=12)
        table = self._table(listing, ("Заметка" if note else "Сохранённый факт",), (180,))
        create = self.add_note if note else self.new_memory
        edit = self.edit_note if note else self.edit_memory
        save = self.save_note if note else self.save_memory
        remove = self.delete_note if note else self.delete_memory
        table.bind("<Double-1>", lambda _: edit())
        table.bind("<Return>", lambda _: edit())
        self._controls(listing, (("Изменить", edit), ("Удалить", remove)))
        self._controls(writing, (("Новая" if note else "Новый факт", create), ("Сохранить", save)))
        hint = tk.Label(writing, text="Новая заметка" if note else "Новый факт", bg=BG, fg=MUTED,
                        font=(FONT, -13), anchor="w", justify="left", wraplength=240)
        hint.pack(fill="x", padx=12, pady=(0, 8))
        footer = tk.Frame(writing, bg=BG)
        footer.pack(side="bottom", fill="x", padx=12, pady=8)
        tk.Label(footer, text="Ctrl + S   сохранить", bg=BG, fg=MUTED, font=(FONT, -12)).pack(side="left")
        counter = tk.Label(footer, text="0 / 1000" if note else "0 / 500", bg=BG, fg=MUTED, font=(FONT, -12))
        counter.pack(side="right")
        editor = tk.Text(writing, bg=PANEL, fg=FG, insertbackground=FG, wrap="word",
                         relief="flat", font=(FONT, -15), padx=15, pady=15, spacing2=4)
        editor.pack(fill="both", expand=True, padx=10)
        editor.bind("<KeyRelease>", lambda _: self.refresh_editor_counters())
        editor.bind("<Control-s>", lambda _: self.editor_shortcut(save))
        editor.bind("<Control-n>", lambda _: self.editor_shortcut(create))
        editor.bind("<Control-Return>", lambda _: self.editor_shortcut(save))
        if note:
            self.note_editor, self.notes, self.note_search = editor, table, query
            self.notes_empty, self.note_hint, self.note_counter = empty, hint, counter
            self.editing_note_id, self.note_baseline = None, ""
        else:
            self.memory_editor, self.memories, self.memory_search = editor, table, query
            self.memory_empty, self.memory_hint, self.memory_counter = empty, hint, counter
            self.editing_memory_id, self.memory_baseline = None, ""

    @staticmethod
    def _placeholder(entry, text):
        hint = tk.Label(entry, text=text, bg=INPUT, fg=MUTED, font=(FONT, -13), cursor="xterm")
        hint.bind("<Button-1>", lambda _: entry.focus_set())

        def update(_=None):
            if entry.get() or entry.focus_get() == entry:
                hint.place_forget()
            else:
                hint.place(x=8, rely=.5, anchor="w")
        entry.bind("<FocusIn>", update)
        entry.bind("<FocusOut>", update)
        update()
        return update

    @staticmethod
    def _search_bar(parent, prompt):
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", padx=10, pady=(8, 8))
        query = tk.StringVar()
        tk.Label(row, image=icon(row, "search"), bg=BG).pack(side="left", padx=(0, 8))
        entry = tk.Entry(row, textvariable=query, bg=INPUT, fg=FG, insertbackground=FG, relief="flat")
        entry.pack(side="left", fill="x", expand=True, ipady=7)
        update = WorkspaceWindow._placeholder(entry, prompt)
        query.trace_add("write", lambda *_: update())
        return query

    @staticmethod
    def _table(parent, labels, widths):
        tree = ttk.Treeview(parent, columns=labels, show="headings", selectmode="browse",
                            height=2, style="Sherlock.Treeview")
        for label, width in zip(labels, widths):
            tree.heading(label, text=label, anchor="w")
            tree.column(label, width=width, anchor="w", stretch=len(labels) != 5 or label == "Задача")
        tree.pack(fill="both", expand=True, padx=10, pady=10)
        scrollbar = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        scrollbar.pack(side="right", fill="y", pady=10, padx=(0, 4), before=tree)
        tree.configure(yscrollcommand=scrollbar.set)
        return tree


    @staticmethod
    def _controls(parent, buttons):
        frame = tk.Frame(parent, bg=BG)
        frame.pack(side="bottom", fill="x", padx=10, pady=(8, 9), before=parent.winfo_children()[0]
                   if parent.pack_slaves() else None)
        for text, command in buttons:
            Action(frame, text, None, command, width=90, height=36,
                   primary=text in ("Сохранить", "Открыть")).pack(side="left", expand=True, fill="x", padx=2)

    def refresh(self):
        selected = self._selected(self.tasks)
        self.tasks.delete(*self.tasks.get_children())
        tasks = self.store.list_tasks()
        priority_labels = {"low": "Низкий", "normal": "Обычный", "high": "Высокий"}
        detailed_tasks = self.store.list_task_estimates()
        projects = self.store.list_task_projects()
        project_names = self.store.list_project_names()
        choices = ("Все проекты", "Без проекта", *project_names)
        self.project_filter_picker.configure(values=choices)
        if self.project_filter.get() not in choices:
            self.project_filter.set("Все проекты")
        selected_project = self.project_filter.get()
        states = {"done": "Готово", "overdue": "Просрочено",
                  "today": "Сегодня", "upcoming": "В работе",
                  "unscheduled": "В работе"}
        active_filter = self.task_filter.get()
        buckets = {
            "Открытые": {"overdue", "today", "upcoming", "unscheduled"},
            "Сегодня": {"today"},
            "Просроченные": {"overdue"},
            "Выполненные": {"done"},
            "Все": set(states),
        }[active_filter]
        task_query = self.task_search.get().strip().casefold()
        visible_tasks = [
            task for task in detailed_tasks
            if task_bucket(task) in buckets
            and task_query in (task[1] + " " + projects.get(task[0], "")).casefold()
            and (selected_project == "Все проекты"
                 or (selected_project == "Без проекта" and not projects.get(task[0], ""))
                 or projects.get(task[0], "") == selected_project)
        ]
        visible_tasks.sort(key=lambda task: (
            {"overdue": 0, "today": 1, "upcoming": 2, "unscheduled": 3, "done": 4}[task_bucket(task)],
            {"high": 0, "normal": 1, "low": 2}.get(task[3], 1),
            task[4] or "9999-99-99", task[0],
        ))
        self.task_count_label.configure(text=f"Показано: {len(visible_tasks)}")
        if visible_tasks:
            self.tasks_hint.pack_forget()
        else:
            empty_text = ("Задач пока нет. Добавь первую выше." if not detailed_tasks else
                          "По запросу задач нет." if task_query else
                          "По выбранному фильтру задач нет.")
            self.tasks_hint.configure(text=empty_text)
            self.tasks_hint.pack(fill="x", padx=10, pady=(0, 3), before=self.tasks)
        for task in visible_tasks:
            task_id, title, done, priority, due_date, minutes = task
            bucket = task_bucket(task)
            tags = (bucket,) if bucket in ("overdue", "today", "done") else (
                ("high",) if priority == "high" else ()
            )
            priority_text = ("● " if priority == "high" else "") + priority_labels.get(priority, "Обычный")
            due_text = "Сегодня" if bucket == "today" else due_date or "—"
            project = projects.get(task_id, "")
            display_title = f"[{project}] {title}" if project else title
            self.tasks.insert("", "end", iid=str(task_id), tags=tags,
                              values=(states[bucket], display_title,
                                      priority_text, due_text,
                                      f"{minutes} мин." if minutes else "—"))
        if selected is not None and self.tasks.exists(str(selected)):
            self.tasks.selection_set(str(selected))
        selected_note = self._selected(self.notes)
        self.notes.delete(*self.notes.get_children())
        notes = self.store.list_notes()
        note_query = self.note_search.get().strip().casefold()
        visible_notes = [(note_id, content) for note_id, content in notes
                         if note_query in content.casefold()]
        self.notes_empty.configure(
            text="Заметок пока нет. Нажми «Новая», чтобы создать первую." if not notes
            else "По запросу заметок не найдено.",
        )
        if visible_notes:
            self.notes_empty.pack_forget()
        else:
            self.notes_empty.pack(fill="x", padx=10, pady=(7, 0), before=self.notes)
        for note_id, content in visible_notes:
            self.notes.insert("", "end", iid=str(note_id), values=(content,))
        if selected_note is not None and self.notes.exists(str(selected_note)):
            self.notes.selection_set(str(selected_note))
        selected_memory = self._selected(self.memories)
        self.memories.delete(*self.memories.get_children())
        memories = self.store.list_memories()
        memory_query = self.memory_search.get().strip().casefold()
        visible_memories = [(memory_id, content) for memory_id, content in memories
                            if memory_query in content.casefold()]
        self.memory_empty.configure(
            text="Память пуста. Добавь факт только по своему желанию." if not memories
            else "По запросу фактов не найдено.",
        )
        if visible_memories:
            self.memory_empty.pack_forget()
        else:
            self.memory_empty.pack(fill="x", padx=10, pady=(7, 0), before=self.memories)
        for memory_id, content in visible_memories:
            self.memories.insert("", "end", iid=str(memory_id), values=(content,))
        if selected_memory is not None and self.memories.exists(str(selected_memory)):
            self.memories.selection_set(str(selected_memory))
        selected_conversation = self._selected(self.conversations)
        self.conversations.delete(*self.conversations.get_children())
        conversations = self.store.list_conversations()
        history_query = self.history_search.get().strip().casefold()
        visible_conversations = [
            (conversation_id, title, created_at)
            for conversation_id, title, created_at in conversations
            if history_query in title.casefold()
        ]
        self.history_empty.configure(
            text="Сохранённых разговоров пока нет." if not conversations
            else "По этому запросу разговоров не найдено.",
        )
        if visible_conversations:
            self.history_empty.pack_forget()
        else:
            self.history_empty.pack(fill="x", padx=10, pady=(7, 0),
                                    before=self.conversations)
        for conversation_id, title, created_at in visible_conversations:
            self.conversations.insert("", "end", iid=str(conversation_id),
                                      values=(title, created_at))
        if selected_conversation is not None and self.conversations.exists(str(selected_conversation)):
            self.conversations.selection_set(str(selected_conversation))
        open_count = sum(not done for _, _, done in tasks)
        overdue_count = sum(task_bucket(task) == "overdue" for task in detailed_tasks)
        today_count = sum(task_bucket(task) == "today" for task in detailed_tasks)
        summaries = (
            f"В работе: {open_count}     ·     Сегодня: {today_count}     ·     Просрочено: {overdue_count}",
            f"Заметок: {len(visible_notes)}", f"Фактов: {len(visible_memories)}",
            f"Диалогов: {len(visible_conversations)}",
        )
        self.status.configure(text=summaries[self.tabs.index("current")])

    @staticmethod
    def _selected(table):
        ids = table.selection()
        return int(ids[0]) if ids else None

    def add_task(self):
        self.open_task_editor()

    def add_quick_task(self, event=None):
        title = self.quick_task_title.get()
        if self.create_task(title):
            self.quick_task_title.delete(0, "end")
            self.quick_task_title.focus_set()
        return "break"

    def create_task(self, title):
        try:
            self.store.add_task(title)
            self.task_filter.set("Открытые")
            self.task_search.set("")
            self.refresh()
            return True
        except ValueError as exc:
            messagebox.showwarning("Проверь текст", str(exc), parent=self.window)
            return False

    def edit_task_details(self):
        task_id = self._selected(self.tasks)
        if task_id is None:
            self.status.configure(text="Сначала выбери задачу.")
            return
        self.open_task_editor(task_id)

    def open_task_editor(self, task_id=None):
        """Single editor for title, priority, deadline and estimated minutes."""
        task = None
        if task_id is not None:
            task = next(
                (item for item in self.store.list_task_estimates() if item[0] == task_id),
                None,
            )
            if task is None:
                self.status.configure(text="Задача больше не найдена. Обнови список.")
                return
        owner = self.window.winfo_toplevel()
        editor = tk.Toplevel(owner)
        editor.title("Новая задача" if task is None else f"Задача №{task_id}")
        editor.configure(bg=BG)
        editor.geometry("480x530")
        editor.resizable(False, False)
        editor.transient(owner)
        content = tk.Frame(editor, bg=BG, padx=22, pady=18)
        content.pack(fill="both", expand=True)

        tk.Label(content, text="Новая задача" if task is None else "Редактирование задачи",
                 bg=BG, fg=FG, font=("Segoe UI", 18, "bold")).pack(anchor="w")
        tk.Label(content, text="Все изменения сохраняются только на этом компьютере.",
                 bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 14))

        title_var = tk.StringVar(value=task[1] if task else "")
        priority_labels = {"low": "Низкий", "normal": "Обычный", "high": "Высокий"}
        priority_var = tk.StringVar(value=priority_labels.get(task[3], "Обычный") if task else "Обычный")
        due_var = tk.StringVar(value=(task[4] or "") if task else "")
        minutes_var = tk.StringVar(value=str(task[5]) if task and task[5] else "")
        project_var = tk.StringVar(value=self.store.list_task_projects().get(task_id, "") if task else "")

        tk.Label(content, text="Название задачи", bg=BG, fg=FG).pack(anchor="w")
        title_input = tk.Entry(content, textvariable=title_var, bg=INPUT, fg=FG,
                               insertbackground=FG, relief="flat", font=("Segoe UI", 11))
        title_input.pack(fill="x", ipady=7, pady=(4, 9))
        tk.Label(content, text="Проект (необязательно)", bg=BG, fg=FG).pack(anchor="w")
        tk.Entry(content, textvariable=project_var, bg=INPUT, fg=FG,
                 insertbackground=FG, relief="flat").pack(fill="x", ipady=6, pady=(4, 11))

        details = tk.Frame(content, bg=BG)
        details.pack(fill="x", pady=(0, 11))
        priority_column = tk.Frame(details, bg=BG)
        priority_column.pack(side="left", fill="x", expand=True, padx=(0, 10))
        tk.Label(priority_column, text="Приоритет", bg=BG, fg=FG).pack(anchor="w")
        ttk.Combobox(priority_column, textvariable=priority_var, state="readonly",
                     values=("Низкий", "Обычный", "Высокий"),
                     style="Sherlock.TCombobox", width=17).pack(fill="x", pady=(4, 0))
        minutes_column = tk.Frame(details, bg=BG)
        minutes_column.pack(side="left", fill="x", expand=True)
        tk.Label(minutes_column, text="Оценка, минуты", bg=BG, fg=FG).pack(anchor="w")
        tk.Entry(minutes_column, textvariable=minutes_var, bg=INPUT, fg=FG,
                 insertbackground=FG, relief="flat").pack(fill="x", ipady=7, pady=(4, 0))

        tk.Label(content, text="Срок · ГГГГ-ММ-ДД (необязательно)",
                 bg=BG, fg=FG).pack(anchor="w")
        tk.Entry(content, textvariable=due_var, bg=INPUT, fg=FG,
                 insertbackground=FG, relief="flat").pack(fill="x", ipady=7, pady=(4, 7))
        shortcuts = tk.Frame(content, bg=BG)
        shortcuts.pack(fill="x", pady=(0, 12))
        for label, value in (
            ("Сегодня", date.today().isoformat()),
            ("Завтра", (date.today() + timedelta(days=1)).isoformat()),
            ("Без срока", ""),
        ):
            tk.Button(shortcuts, text=label, command=lambda v=value: due_var.set(v),
                      bg=PANEL, fg=FG, relief="flat", padx=10, pady=5).pack(
                          side="left", padx=(0, 6))

        def save():
            minutes_text = minutes_var.get().strip()
            try:
                minutes = int(minutes_text) if minutes_text else None
                priority = {"Низкий": "low", "Обычный": "normal", "Высокий": "high"}[priority_var.get()]
                if task is None:
                    self.store.add_task_full(title_var.get(), priority, due_var.get().strip(), minutes, project_var.get())
                elif not self.store.save_task_fields(
                    task_id, title_var.get(), priority, due_var.get().strip(), minutes, project_var.get(),
                ):
                    messagebox.showwarning(
                        "Задача не найдена", "Задача удалена. Обнови список.", parent=editor,
                    )
                    return
            except ValueError as exc:
                messagebox.showwarning("Проверь данные", str(exc), parent=editor)
                return
            editor.destroy()
            self.task_filter.set("Открытые" if task is None else self.task_filter.get())
            if task is None:
                self.task_search.set("")
            self.refresh()
            self.status.configure(text="Задача создана." if task is None else "Изменения сохранены.")

        actions = tk.Frame(content, bg=BG)
        actions.pack(fill="x")
        tk.Button(actions, text="Сохранить", command=save, bg=ACCENT, fg=BG,
                  relief="flat", padx=17, pady=9).pack(side="right")
        tk.Button(actions, text="Отмена", command=editor.destroy, bg=PANEL, fg=FG,
                  relief="flat", padx=14, pady=9).pack(side="right", padx=(0, 8))
        tk.Label(content, text="Ctrl+Enter — сохранить · Esc — отмена",
                 bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(
                     anchor="w", pady=(8, 0))
        editor.bind("<Control-Return>", lambda _event: (save(), "break")[1])
        editor.bind("<Escape>", lambda _event: editor.destroy())
        editor.grab_set()
        title_input.focus_set()

    def edit_task_estimate(self):
        task_id = self._selected(self.tasks)
        if task_id is None:
            self.status.configure(text="Сначала выбери задачу.")
            return
        entry = next((item for item in self.store.list_task_estimates() if item[0] == task_id), None)
        if entry is None:
            return
        value = simpledialog.askstring(
            "Длительность задачи",
            "Примерное время в минутах (5–1440). Пустое поле — неизвестно.",
            initialvalue=str(entry[5]) if entry[5] else "", parent=self.window)
        if value is None:
            return
        try:
            stripped = value.strip()
            minutes = int(stripped) if stripped else None
            self.store.update_task_estimate(task_id, minutes)
            self.refresh()
        except ValueError as exc:
            messagebox.showwarning("Проверь длительность", str(exc), parent=self.window)

    def complete_task(self):
        task_id = self._selected(self.tasks)
        if task_id is not None and self.store.complete_task(task_id):
            self.refresh()
            self.status.configure(text="Задача отмечена выполненной.")

    def restore_task(self):
        task_id = self._selected(self.tasks)
        if task_id is not None and self.store.reopen_task(task_id):
            self.refresh()
            self.status.configure(text="Задача возвращена в работу.")

    def toggle_task_shortcut(self, _event=None):
        """Space completes or restores the selected task depending on its state."""
        task_id = self._selected(self.tasks)
        if task_id is None:
            return "break"
        row = next((item for item in self.store.list_tasks() if item[0] == task_id), None)
        if row is not None:
            if row[2]:
                self.restore_task()
            else:
                self.complete_task()
        return "break"

    def delete_task(self):
        task_id = self._selected(self.tasks)
        if task_id is not None and messagebox.askyesno("Удалить задачу?", "Удалить выбранную задачу?", parent=self.window):
            if self.store.delete_task(task_id):
                self.refresh()
                self.status.configure(text="Задача перенесена в архив. Нажми «Отменить удаление», чтобы вернуть её.")

    def undo_delete_task(self):
        task_id = self.store.restore_last_deleted_task()
        if task_id is None:
            self.status.configure(text="Нет удалённых задач для восстановления.")
            return
        self.task_filter.set("Все")
        self.task_search.set("")
        self.refresh()
        self.tasks.selection_set(str(task_id))
        self.tasks.see(str(task_id))
        self.status.configure(text="Удалённая задача восстановлена.")

    @staticmethod
    def editor_shortcut(callback):
        callback()
        return "break"

    def refresh_editor_counters(self):
        note_length = len(self.note_editor.get("1.0", "end-1c"))
        memory_length = len(self.memory_editor.get("1.0", "end-1c"))
        self.note_counter.configure(
            text=f"{note_length} / 1000",
            fg="#ffb0a5" if note_length > 1000 else MUTED,
        )
        self.memory_counter.configure(
            text=f"{memory_length} / 500",
            fg="#ffb0a5" if memory_length > 500 else MUTED,
        )

    def confirm_editor_discard(self, kind):
        """Keep local drafts unless the user explicitly discards them."""
        editor = self.note_editor if kind == "note" else self.memory_editor
        baseline = self.note_baseline if kind == "note" else self.memory_baseline
        current = editor.get("1.0", "end-1c")
        if current == baseline:
            return True
        return messagebox.askyesno(
            "Несохранённые изменения",
            "Текст ещё не сохранён. Отменить изменения и продолжить?",
            parent=self.window.winfo_toplevel(),
        )

    def add_note(self):
        if not self.confirm_editor_discard("note"):
            return
        self.editing_note_id = None
        self.note_baseline = ""
        self.note_editor.delete("1.0", "end")
        self.note_hint.configure(text="Новая заметка · до 1000 символов")
        self.note_editor.focus_set()
        self.refresh_editor_counters()

    def edit_note(self):
        note_id = self._selected(self.notes)
        if note_id is None:
            self.status.configure(text="Выбери заметку для редактирования.")
            return
        if not self.confirm_editor_discard("note"):
            return
        values = self.notes.item(str(note_id), "values")
        self.editing_note_id = note_id
        self.note_baseline = values[0] if values else ""
        self.note_editor.delete("1.0", "end")
        self.note_editor.insert("1.0", values[0] if values else "")
        self.note_hint.configure(text=f"Редактирование заметки №{note_id}")
        self.refresh_editor_counters()
        self.note_editor.focus_set()

    def save_note(self):
        content = self.note_editor.get("1.0", "end-1c")
        was_editing = self.editing_note_id is not None
        try:
            if self.editing_note_id is None:
                self.store.add_note(content)
            elif not self.store.update_note(self.editing_note_id, content):
                self.status.configure(text="Заметка уже удалена. Обнови список.")
                return
            self.note_baseline = content
            self.add_note()
            self.refresh()
            self.status.configure(text="Заметка обновлена и сохранена." if was_editing
                                  else "Новая заметка сохранена.")
        except ValueError as exc:
            messagebox.showwarning("Проверь текст", str(exc), parent=self.window)

    def delete_note(self):
        note_id = self._selected(self.notes)
        if note_id is not None and messagebox.askyesno("Удалить заметку?", "Удалить выбранную заметку?", parent=self.window):
            self.store.delete_note(note_id)
            if self.editing_note_id == note_id:
                self.note_baseline = self.note_editor.get("1.0", "end-1c")
                self.add_note()
            self.refresh()

    def new_memory(self):
        if not self.confirm_editor_discard("memory"):
            return
        self.editing_memory_id = None
        self.memory_baseline = ""
        self.memory_editor.delete("1.0", "end")
        self.memory_hint.configure(text="Новый факт · сохраняется только после нажатия «Сохранить»")
        self.memory_editor.focus_set()
        self.refresh_editor_counters()

    def edit_memory(self):
        memory_id = self._selected(self.memories)
        if memory_id is None:
            self.status.configure(text="Выбери факт памяти.")
            return
        if not self.confirm_editor_discard("memory"):
            return
        values = self.memories.item(str(memory_id), "values")
        self.editing_memory_id = memory_id
        self.memory_baseline = values[0] if values else ""
        self.memory_editor.delete("1.0", "end")
        self.memory_editor.insert("1.0", values[0] if values else "")
        self.memory_hint.configure(text=f"Редактирование факта №{memory_id}")
        self.refresh_editor_counters()
        self.memory_editor.focus_set()

    def save_memory(self):
        content = self.memory_editor.get("1.0", "end-1c")
        was_editing = self.editing_memory_id is not None
        try:
            if self.editing_memory_id is None:
                self.store.add_memory(content)
            elif not self.store.update_memory(self.editing_memory_id, content):
                self.status.configure(text="Факт уже удалён.")
                return
            self.memory_baseline = content
            self.new_memory()
            self.refresh()
            self.status.configure(text="Факт памяти обновлён и сохранён." if was_editing
                                  else "Новый факт памяти сохранён.")
        except ValueError as exc:
            messagebox.showwarning("Проверь текст", str(exc), parent=self.window)

    def delete_memory(self):
        memory_id = self._selected(self.memories)
        if memory_id is not None and messagebox.askyesno(
                "Удалить память?", "Навсегда удалить выбранный факт?",
                parent=self.window):
            self.store.delete_memory(memory_id)
            if self.editing_memory_id == memory_id:
                self.memory_baseline = self.memory_editor.get("1.0", "end-1c")
                self.new_memory()
            self.refresh()

    def open_conversation(self):
        conversation_id = self._selected(self.conversations)
        if conversation_id is None or self.on_open_conversation is None:
            return
        messages = self.store.load_conversation(conversation_id)
        if messages is not None:
            self.on_open_conversation(messages)

    def delete_conversation(self):
        conversation_id = self._selected(self.conversations)
        if conversation_id is not None and messagebox.askyesno(
                "Удалить диалог?", "Удалить эту сохранённую копию диалога?",
                parent=self.window):
            self.store.delete_conversation(conversation_id)
            self.refresh()

    def select_tab(self, index):
        index = index if index in (0, 1, 2, 3) else 0
        self.title.configure(text=SECTIONS[index][0])
        self.caption.configure(text=SECTIONS[index][1])
        self.tabs.select(index)
        self.refresh()

    def close(self):
        if not self.confirm_editor_discard("note"):
            return False
        if not self.confirm_editor_discard("memory"):
            return False
        self.store.close()
        if not self.embedded:
            self.window.destroy()
        return True


def open_workspace(parent, initial_tab=0):
    child = tk.Toplevel(parent)
    WorkspaceWindow(child, initial_tab=initial_tab)
    return child


def main():
    root = tk.Tk()
    WorkspaceWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
