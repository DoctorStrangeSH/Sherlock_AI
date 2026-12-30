"""Task archive and project editor dialogs."""
import tkinter as tk
from tkinter import ttk, messagebox
from desktop_theme import BACKGROUND as BG, SURFACE as PANEL, TEXT as FG, INPUT, MUTED, ACCENT


class ProjectDialogs:
    def open_project_overview(self):
        """Show a local project dashboard with direct navigation to its tasks."""
        owner = self.window.winfo_toplevel()
        overview = tk.Toplevel(owner)
        overview.title("Sherlock AI · Обзор проектов")
        overview.geometry("990x470")
        overview.minsize(800, 350)
        overview.configure(bg=BG)
        overview.transient(owner)
        self.project_overview_window = overview
        tk.Label(overview, text="Обзор проектов", bg=BG, fg=FG,
                 font=("Segoe UI", 17, "bold")).pack(anchor="w", padx=18, pady=(16, 3))
        tk.Label(overview, text="Только активные задачи · оценка времени не включает задачи без длительности",
                 bg=BG, fg=MUTED).pack(anchor="w", padx=18, pady=(0, 12))
        columns = ("project", "priority", "progress", "total", "open", "done", "overdue", "today", "estimate")
        table = ttk.Treeview(overview, columns=columns, show="headings",
                             selectmode="browse", style="Sherlock.Treeview")
        self.project_overview_table = table
        for column, title, width in (
            ("project", "Проект", 185), ("priority", "Важность", 95),
            ("progress", "Прогресс", 125), ("total", "Всего", 65),
            ("open", "Открыто", 75), ("done", "Готово", 75),
            ("overdue", "Просрочено", 105), ("today", "Сегодня", 80),
            ("estimate", "План", 110),
        ):
            table.heading(column, text=title)
            table.column(column, width=width, anchor="w" if column == "project" else "center")
        table.pack(fill="both", expand=True, padx=18, pady=(0, 9))
        table.tag_configure("attention", foreground="#ffb0a5")
        table.tag_configure("high", foreground="#f8c978")
        table.tag_configure("finished", foreground="#98e7c9")
        summary = tk.Label(overview, text="", bg=BG, fg=MUTED)
        summary.pack(anchor="w", padx=18, pady=(0, 8))

        def reload_items():
            table.delete(*table.get_children())
            rows = self.store.list_project_overview()
            priorities = {name.casefold(): priority for name, _desc, _goal, priority
                          in self.store.list_project_details()}
            labels = {"low": "Низкий", "normal": "Обычный", "high": "Высокий"}
            for index, (project, total, opened, done, overdue, due_today, minutes, unknown) in enumerate(rows):
                duration = f"{minutes // 60} ч {minutes % 60} мин" if minutes else "0 мин"
                if unknown:
                    duration += " + ?"
                priority = priorities.get(project.casefold(), "normal")
                percent = round(done * 100 / total) if total else 0
                filled = min(10, round(percent / 10))
                progress = f"{'▰' * filled}{'▱' * (10 - filled)} {percent}%"
                tag = "attention" if overdue else "finished" if total and not opened else (
                    "high" if priority == "high" else ""
                )
                table.insert("", "end", iid=str(index),
                             values=(project or "Без проекта", labels[priority], progress,
                                     total, opened, done, overdue, due_today, duration),
                             tags=(tag,) if tag else ())
            summary.configure(text=f"Проектов: {sum(bool(row[0]) for row in rows)} · "
                                   f"Задач: {sum(row[1] for row in rows)}")
            self._project_overview_names = [row[0] for row in rows]

        def edit_project(create=False):
            selected = table.selection()
            existing = self._project_overview_names[int(selected[0])] if selected and not create else ""
            existing_details = next(
                (item for item in self.store.list_project_details() if item[0] == existing),
                None,
            )
            editor = tk.Toplevel(overview)
            editor.title("Sherlock AI · Проект")
            editor.geometry("540x500")
            editor.minsize(460, 440)
            editor.configure(bg=BG)
            editor.transient(overview)
            self.project_editor_window = editor
            tk.Label(editor, text="Новый проект" if not existing else "Карточка проекта",
                     bg=BG, fg=FG, font=("Segoe UI", 16, "bold")).pack(
                         anchor="w", padx=18, pady=(15, 10))
            tk.Label(editor, text="Название", bg=BG, fg=MUTED).pack(anchor="w", padx=18)
            name_input = tk.Entry(editor, bg=INPUT, fg=FG, insertbackground=FG, relief="flat")
            name_input.pack(fill="x", padx=18, pady=(3, 10), ipady=7)
            name_input.insert(0, existing)
            if existing:
                name_input.configure(state="disabled")
            tk.Label(editor, text="Описание", bg=BG, fg=MUTED).pack(anchor="w", padx=18)
            description_input = tk.Text(editor, height=3, bg=INPUT, fg=FG,
                                        insertbackground=FG, relief="flat", wrap="word")
            description_input.pack(fill="x", padx=18, pady=(3, 10))
            tk.Label(editor, text="Цель проекта", bg=BG, fg=MUTED).pack(anchor="w", padx=18)
            goal_input = tk.Text(editor, height=3, bg=INPUT, fg=FG,
                                  insertbackground=FG, relief="flat", wrap="word")
            goal_input.pack(fill="x", padx=18, pady=(3, 10))
            tk.Label(editor, text="Приоритет проекта", bg=BG, fg=MUTED).pack(
                anchor="w", padx=18)
            priority_labels = {"Низкий": "low", "Обычный": "normal", "Высокий": "high"}
            priority_values = {value: label for label, value in priority_labels.items()}
            priority_picker = ttk.Combobox(editor, state="readonly",
                                          values=tuple(priority_labels),
                                          style="Sherlock.TCombobox")
            priority_picker.pack(fill="x", padx=18, pady=(3, 10))
            priority_picker.set(priority_values.get(
                existing_details[3] if existing_details else "normal", "Обычный"
            ))
            if existing_details:
                description_input.insert("1.0", existing_details[1])
                goal_input.insert("1.0", existing_details[2])

            def save():
                try:
                    self.store.save_project(
                        existing or name_input.get(),
                        description_input.get("1.0", "end-1c"),
                        goal_input.get("1.0", "end-1c"),
                        priority_labels[priority_picker.get()],
                    )
                except ValueError as exc:
                    messagebox.showerror("Ошибка проекта", str(exc), parent=editor)
                    return
                reload_items()
                self.refresh()
                self.status.configure(text="Проект сохранён на этом компьютере.")
                editor.destroy()

            tk.Button(editor, text="Сохранить проект", command=save,
                      bg=ACCENT, fg=BG, relief="flat", padx=14, pady=9).pack(
                          anchor="w", padx=18, pady=(4, 12))
            editor.bind("<Escape>", lambda _event: editor.destroy())
            name_input.focus_set()

        def open_selected(_event=None):
            selection = table.selection()
            if not selection:
                return
            name = self._project_overview_names[int(selection[0])]
            self.project_filter.set(name or "Без проекта")
            self.task_filter.set("Все")
            self.task_search.set("")
            self.refresh()
            self.select_tab(0)
            overview.destroy()
            self.status.configure(text=f"Открыты задачи проекта: {name or 'Без проекта'}.")

        reload_items()
        controls = tk.Frame(overview, bg=BG)
        controls.pack(fill="x", padx=18, pady=(0, 14))
        tk.Button(controls, text="Открыть задачи проекта", command=open_selected,
                  bg=ACCENT, fg=BG, relief="flat", padx=14, pady=8).pack(side="left")
        tk.Button(controls, text="+ Проект", command=lambda: edit_project(True),
                  bg=PANEL, fg=FG, relief="flat", padx=12, pady=8).pack(side="left", padx=8)
        tk.Button(controls, text="Обновить", command=reload_items,
                  bg=PANEL, fg=FG, relief="flat", padx=12, pady=8).pack(side="left", padx=8)
        tk.Button(controls, text="Закрыть", command=overview.destroy,
                  bg=PANEL, fg=FG, relief="flat", padx=12, pady=8).pack(side="right")
        tk.Button(controls, text="Описание / цель", command=edit_project,
                  bg=PANEL, fg=FG, relief="flat", padx=12, pady=8).pack(side="left")
        table.bind("<Double-1>", open_selected)
        overview.bind("<Escape>", lambda _event: overview.destroy())

    def open_task_archive(self):
        """Browse and restore any deleted task without permanent deletion."""
        owner = self.window.winfo_toplevel()
        archive = tk.Toplevel(owner)
        archive.title("Sherlock AI · Архив задач")
        archive.geometry("700x430")
        archive.minsize(550, 340)
        archive.configure(bg=BG)
        archive.transient(owner)
        self.archive_window = archive
        tk.Label(archive, text="Архив удалённых задач", bg=BG, fg=FG,
                 font=("Segoe UI", 17, "bold")).pack(anchor="w", padx=18, pady=(16, 3))
        tk.Label(archive, text="Задачи хранятся локально. Выбери запись для восстановления.",
                 bg=BG, fg=MUTED).pack(anchor="w", padx=18, pady=(0, 8))
        query = tk.StringVar(archive)
        self.archive_query = query
        search = tk.Entry(archive, textvariable=query, bg=INPUT, fg=FG,
                          insertbackground=FG, relief="flat")
        search.pack(fill="x", padx=18, ipady=7, pady=(0, 8))
        table = ttk.Treeview(archive, columns=("title", "priority", "deleted"),
                             show="headings", selectmode="browse",
                             style="Sherlock.Treeview")
        self.archive_table = table
        for column, label, width in (
            ("title", "Задача", 350),
            ("priority", "Приоритет", 100),
            ("deleted", "Удалена", 145),
        ):
            table.heading(column, text=label)
            table.column(column, width=width, anchor="w")
        table.pack(fill="both", expand=True, padx=18, pady=(0, 8))
        priority_labels = {"low": "Низкий", "normal": "Обычный", "high": "Высокий"}

        def reload_items(*_args):
            table.delete(*table.get_children())
            needle = query.get().strip().casefold()
            for archive_id, title, _done, priority, _due, _minutes, deleted_at in self.store.list_deleted_tasks():
                if needle in title.casefold():
                    table.insert("", "end", iid=str(archive_id),
                                 values=(title, priority_labels.get(priority, "Обычный"), deleted_at))
        query.trace_add("write", reload_items)
        reload_items()

        def restore_selected(_event=None):
            selected = table.selection()
            if not selected:
                self.status.configure(text="Выбери задачу в архиве.")
                return
            task_id = self.store.restore_deleted_task(int(selected[0]))
            if task_id is None:
                reload_items()
                self.status.configure(text="Запись уже отсутствует в архиве.")
                return
            self.task_filter.set("Все")
            self.task_search.set("")
            self.refresh()
            self.tasks.selection_set(str(task_id))
            self.tasks.see(str(task_id))
            reload_items()
            self.status.configure(text="Задача восстановлена из архива.")

        controls = tk.Frame(archive, bg=BG)
        controls.pack(fill="x", padx=18, pady=(0, 14))
        tk.Button(controls, text="Восстановить выбранную", command=restore_selected,
                  bg=ACCENT, fg=BG, relief="flat", padx=14, pady=8).pack(side="left")
        tk.Button(controls, text="Закрыть", command=archive.destroy,
                  bg=PANEL, fg=FG, relief="flat", padx=12, pady=8).pack(side="right")
        table.bind("<Double-1>", restore_selected)
        archive.bind("<Escape>", lambda _event: archive.destroy())
        search.focus_set()
