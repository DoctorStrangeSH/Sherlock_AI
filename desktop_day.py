"""Daily agenda, focus timer and schedule controls."""
import sqlite3
from datetime import date, timedelta, datetime
import tkinter as tk
from tkinter import ttk, messagebox
from desktop_theme import text_view, Action
from offline_workspace import OfflineWorkspace
from local_action_policy import may_execute
from day_overview import build_day_overview
from desktop_theme import BACKGROUND, SURFACE, INPUT, TEXT, MUTED, ACCENT, panel, scroller


class DayPage:
    def build_day(self):
        self.day_page = tk.Frame(self.content_area, bg=BACKGROUND)
        self.day_canvas, self.day_content = scroller(self.day_page)
        controls = tk.Frame(self.day_content, bg=BACKGROUND)
        controls.pack(fill="x", padx=28, pady=(22, 12))
        tk.Label(controls, text="Мой день", font=("Segoe UI", -27, "bold"),
                 bg=BACKGROUND, fg=TEXT).pack(side="left")
        Action(controls, "Все задачи", "tasks", lambda: self.show_page("tasks"),
               width=149, primary=True).pack(side="right")
        Action(controls, "Обновить", None, self.refresh_day_page, width=110,
               plain=True).pack(side="right", padx=8)
        self.day_summary = tk.Label(self.day_content, bg=BACKGROUND, fg=MUTED, justify="left",
                                    anchor="w", font=("Segoe UI", -14))
        self.day_summary.pack(fill="x", padx=28, pady=(0, 15))
        metrics = tk.Frame(self.day_content, bg=BACKGROUND)
        metrics.pack(fill="x", padx=28, pady=(0, 8))
        self.day_metric_values = {}
        for key, title in (("tasks", "АКТУАЛЬНЫЕ ЗАДАЧИ"),
                           ("focus", "ФОКУС СЕГОДНЯ"),
                           ("load", "ОЦЕНКА НАГРУЗКИ")):
            column = len(self.day_metric_values)
            metrics.columnconfigure(column, weight=1, uniform="stats")
            surface, card = panel(metrics, pad=13)
            surface.grid(column=column, row=0, sticky="ew", padx=(0, 9 if column < 2 else 0))
            tk.Label(card, text=title, bg=SURFACE, fg=MUTED,
                     font=("Segoe UI", 8, "bold")).pack(anchor="w")
            value = tk.Label(card, text="—", bg=SURFACE, fg=TEXT,
                             font=("Segoe UI", -21, "bold"))
            value.pack(anchor="w", pady=(5, 0))
            self.day_metric_values[key] = value
        self.day_progress = ttk.Progressbar(self.day_content, mode="determinate", maximum=100)
        self.day_progress.pack(fill="x", padx=28, pady=(3, 17), ipady=0)
        day_tabs = tk.Frame(self.day_content, bg=BACKGROUND)
        day_tabs.pack(fill="x", padx=28, pady=(0, 8))
        self.day_tab_buttons = {}
        for key, label in (("tasks", "Задачи и фокус"), ("analytics", "Расписание и аналитика")):
            button = Action(day_tabs, label, None, lambda tab=key: self.show_day_panel(tab),
                            width=165 if key == "tasks" else 228, height=38, plain=True)
            button.pack(side="left", padx=(0, 8))
            self.day_tab_buttons[key] = button
        self.day_action_panel = tk.Frame(self.day_content, bg=BACKGROUND)
        self.day_analysis_panel = tk.Frame(self.day_content, bg=BACKGROUND)
        task_toolbar = tk.Frame(self.day_action_panel, bg=BACKGROUND)
        task_toolbar.pack(fill="x", padx=28, pady=(0, 5))
        tk.Label(task_toolbar, text="Ближайшие задачи", bg=BACKGROUND, fg=TEXT,
                 font=("Segoe UI", 11, "bold")).pack(side="left")
        tk.Button(task_toolbar, text="Выполнено", command=self.complete_day_task,
                  bg=INPUT, fg=TEXT, relief="flat", padx=12, pady=6).pack(side="right")
        self.day_tasks = tk.Listbox(self.day_action_panel, height=3, bg=SURFACE, fg=TEXT,
                                    selectbackground=ACCENT, selectforeground=BACKGROUND,
                                    borderwidth=0, highlightthickness=0,
                                    font=("Segoe UI", 10))
        self.day_tasks.pack(fill="x", padx=28, pady=(2, 6))
        self.day_empty_tasks = tk.Label(
            self.day_action_panel, text="На сегодня открытых задач нет.",
            bg=SURFACE, fg=MUTED, padx=16, pady=16, anchor="w",
            font=("Segoe UI", 10),
        )
        self.day_task_rows = []
        self.focus_surface, focus_card = panel(self.day_action_panel, pad=15)
        self.focus_surface.pack(fill="x", padx=28, pady=(2, 10))
        self.focus_label = tk.Label(
            focus_card, text="ГОТОВ К РАБОТЕ", bg=SURFACE, fg=MUTED,
            anchor="w", font=("Segoe UI", 9, "bold"),
        )
        self.focus_label.pack(fill="x")
        self.focus_timer_value = tk.Label(
            focus_card, text="00:00", bg=SURFACE, fg="#79debd",
            anchor="w", font=("Segoe UI", 32, "bold"),
        )
        self.focus_timer_value.pack(fill="x", pady=(4, 3))
        self.focus_task_value = tk.Label(
            focus_card, text="Выбери задачу и нажми «Начать».",
            bg=SURFACE, fg=TEXT, anchor="w", justify="left",
            wraplength=430, font=("Segoe UI", 10),
        )
        self.focus_task_value.pack(fill="x", pady=(0, 6))
        self.focus_progress = ttk.Progressbar(
            focus_card, mode="determinate", maximum=100,
        )
        self.focus_progress.pack(fill="x", pady=(1, 4), ipady=0)
        self.focus_progress_label = tk.Label(
            focus_card, text="Оценка времени не задана",
            bg=SURFACE, fg=MUTED, anchor="w",
            font=("Segoe UI", 9),
        )
        self.focus_progress_label.pack(fill="x", pady=(0, 10))
        focus_controls = tk.Frame(focus_card, bg=SURFACE)
        focus_controls.pack(fill="x")
        self.focus_buttons = {}
        for key, label, action in (
            ("start", "Начать", self.start_focus),
            ("pause", "Пауза", self.toggle_focus),
            ("finish", "Завершить", self.finish_focus),
        ):
            button = tk.Button(
                focus_controls, text=label, command=action,
                bg=ACCENT if key == "start" else INPUT,
                fg=BACKGROUND if key == "start" else TEXT,
                relief="flat", padx=10, pady=8,
            )
            button.pack(side="left", padx=(0, 8))
            self.focus_buttons[key] = button
        self.refresh_focus_label()
        self.day_feedback = tk.Label(self.day_action_panel, text="", bg=BACKGROUND, fg=MUTED,
                                     anchor="w", justify="left")
        self.day_feedback.pack(fill="x", padx=28, pady=(0, 5))
        self.day_rebalance_section = tk.Frame(self.day_action_panel, bg=BACKGROUND)
        tk.Label(self.day_rebalance_section, text="Предложенные задачи для переноса",
                 bg=BACKGROUND, fg=TEXT,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=28)
        self.day_rebalance_tasks = tk.Listbox(
            self.day_rebalance_section, height=3, selectmode="extended",
            bg=SURFACE, fg=TEXT, selectbackground=ACCENT,
            selectforeground=BACKGROUND, borderwidth=0,
            highlightthickness=0, exportselection=False,
            font=("Segoe UI", 10),
        )
        self.day_rebalance_tasks.pack(fill="x", padx=28, pady=(5, 6))
        self.day_rebalance_rows = []
        self.day_rebalance_date = None
        tk.Button(self.day_rebalance_section, text="→ Предпросмотр и перенос выбранных на завтра",
                  command=self.confirm_day_rebalance, bg=INPUT, fg=TEXT,
                  relief="flat", padx=12, pady=7).pack(
                      anchor="w", padx=28, pady=(0, 10))
        reading, self.day_text = text_view(self.day_analysis_panel, wrap="word", bg=SURFACE, fg=TEXT,
                                    font=("Segoe UI", 10), relief="flat", padx=16,
                                    pady=14, state="disabled")
        reading.pack(fill="both", expand=True, padx=24, pady=(0, 18))
        self.day_text.tag_configure("active_block", foreground="#79debd",
                                    background="#203a39", font=("Segoe UI", 10, "bold"))
        self.day_text.tag_configure("past_block", foreground="#7e90ad")
        self.day_text.tag_configure("future_block", foreground="#d2dcff")
        self.show_day_panel("tasks")

    def selected_day_task(self):
        selected = self.day_tasks.curselection()
        if selected and selected[0] < len(self.day_task_rows):
            return self.day_task_rows[selected[0]]
        return None

    def start_focus(self) -> None:
        selected = self.selected_day_task()
        if selected is None:
            self.day_feedback.configure(text="Выбери задачу для фокусировки.")
            return
        try:
            self.focus_session.start(*selected)
            self.focus_target_minutes = None
            try:
                with OfflineWorkspace() as workspace:
                    for task in workspace.list_task_estimates():
                        if task[0] == selected[0]:
                            self.focus_target_minutes = task[5]
                            break
            except (OSError, sqlite3.Error):
                pass
            self.day_feedback.configure(text="Фокус-сессия начата. Таймер работает локально.")
            self.refresh_focus_label()
        except ValueError as exc:
            self.day_feedback.configure(text=str(exc))

    def toggle_focus(self) -> None:
        try:
            if self.focus_session.paused:
                self.focus_session.resume()
            else:
                self.focus_session.pause()
            self.refresh_focus_label()
        except ValueError as exc:
            self.day_feedback.configure(text=str(exc))

    def finish_focus(self) -> None:
        if not self.focus_session.active:
            self.day_feedback.configure(text="Сначала начни фокус-сессию.")
            return
        task_id, title, duration = self.focus_session.finish()
        self.focus_target_minutes = None
        self.refresh_focus_label()
        self.day_feedback.configure(text=f"Сессия завершена: {duration // 60} мин. {duration % 60} сек.")
        save_approved = duration > 0 and messagebox.askyesno(
            "Сохранить время работы?",
            f"Сохранить {duration // 60} мин. {duration % 60} сек. по задаче #{task_id} в локальной истории?",
            parent=self.root,
        )
        if may_execute("save_focus", confirmed=save_approved):
            try:
                with OfflineWorkspace() as workspace:
                    workspace.save_focus_session(task_id, title, duration, date.today().isoformat())
            except (OSError, sqlite3.Error, ValueError):
                self.day_feedback.configure(text="Сессия завершена, но сохранить время не удалось.")
        if messagebox.askyesno(
            "Отметить задачу выполненной?",
            f"Фокус-сессия по задаче #{task_id} завершена.\n\n{title[:200]}\n\nОтметить задачу выполненной?",
            parent=self.root,
        ) and may_execute("complete_task", confirmed=True):
            try:
                with OfflineWorkspace() as workspace:
                    workspace.complete_task(task_id)
                self.refresh_day_page()
            except (OSError, sqlite3.Error):
                self.day_feedback.configure(text="Сессия завершена, но изменить задачу не удалось.")

    def refresh_focus_label(self) -> None:
        active = self.focus_session.active
        paused = active and self.focus_session.paused
        seconds = self.focus_session.seconds() if active else 0
        self.focus_timer_value.configure(
            text=f"{seconds // 60:02d}:{seconds % 60:02d}",
            fg="#ffd38a" if paused else "#79debd",
        )
        self.focus_label.configure(
            text="ПАУЗА" if paused else "В РАБОТЕ" if active else "ГОТОВ К РАБОТЕ",
            fg="#ffd38a" if paused else "#79debd" if active else MUTED,
        )
        self.focus_task_value.configure(
            text=(f"#{self.focus_session.task_id} · {self.focus_session.title[:75]}"
                  if active else "Выбери задачу и нажми «Начать»."),
        )
        target = self.focus_target_minutes if active else None
        if target:
            self.focus_progress["value"] = min(100, seconds * 100 / (target * 60))
            remaining = max(0, target * 60 - seconds)
            if seconds >= target * 60:
                progress_text = f"Ориентир {target} мин достигнут · +{(seconds - target * 60) // 60} мин"
            else:
                progress_text = (
                    f"Ориентир {target} мин · осталось "
                    f"{remaining // 60} мин {remaining % 60} сек"
                )
            self.focus_progress_label.configure(text=progress_text, fg=TEXT)
        else:
            self.focus_progress["value"] = 0
            self.focus_progress_label.configure(
                text="Оценка времени не задана" if active else "Ожидание начала работы",
                fg=MUTED,
            )
        self.focus_buttons["start"].configure(state="disabled" if active else "normal")
        self.focus_buttons["pause"].configure(
            state="normal" if active else "disabled",
            text="▶ Продолжить" if paused else "Пауза",
        )
        self.focus_buttons["finish"].configure(state="normal" if active else "disabled")

    def tick_focus(self) -> None:
        if self.closed:
            return
        if self.current_page == "day" and self.focus_session.active:
            self.refresh_focus_label()
        self.root.after(1000, self.tick_focus)

    def complete_day_task(self) -> None:
        selection = self.day_tasks.curselection()
        if not selection or selection[0] >= len(self.day_task_rows):
            self.day_feedback.configure(text="Сначала выбери задачу из списка.")
            return
        task_id, title = self.day_task_rows[selection[0]]
        approved = messagebox.askyesno(
            "Завершить задачу?",
            f"Отметить задачу #{task_id} выполненной?\n\n{title[:200]}",
            parent=self.root,
        )
        if not may_execute("complete_task", confirmed=approved):
            return
        try:
            with OfflineWorkspace() as workspace:
                changed = workspace.complete_task(task_id)
            self.day_feedback.configure(text="Задача завершена." if changed else "Задача уже завершена или удалена.")
            self.refresh_day_page()
        except (OSError, sqlite3.Error):
            self.day_feedback.configure(text="Не удалось изменить задачу.")

    def show_day_panel(self, panel: str) -> None:
        """Switch visible day content without rebuilding widgets or losing state."""
        if panel not in ("tasks", "analytics"):
            return
        self.day_action_panel.pack_forget()
        self.day_analysis_panel.pack_forget()
        target = self.day_action_panel if panel == "tasks" else self.day_analysis_panel
        target.pack(fill="both", expand=True)
        for name, button in self.day_tab_buttons.items():
            button.selected = name == panel
            button.draw()

    def confirm_day_rebalance(self) -> None:
        """Show exact due-date changes and require explicit approval."""
        selected = self.day_rebalance_tasks.curselection()
        rows = [self.day_rebalance_rows[index] for index in selected
                if index < len(self.day_rebalance_rows)]
        if not rows:
            self.day_feedback.configure(text="Выбери задачи из списка предложений.")
            return
        day = self.day_rebalance_date
        if day is None or day != date.today().isoformat():
            self.day_feedback.configure(text="Дата изменилась. Обнови страницу.")
            return
        tomorrow = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        preview = "\n".join(
            f"#{task_id} {title[:70]}: {day} → {tomorrow}"
            for task_id, title, _, _ in rows
        )
        approved = messagebox.askyesno(
            "Подтвердить перенос задач?",
            "Изменятся только сроки выбранных задач:\n\n" + preview +
            "\n\nПеренести эти задачи на завтра?",
            parent=self.root,
        )
        if not may_execute("defer_tasks", confirmed=approved):
            return
        try:
            with OfflineWorkspace() as workspace:
                changed = workspace.defer_nonurgent_tasks(
                    day, [task_id for task_id, _, _, _ in rows],
                )
            self.refresh_day_page()
            self.day_feedback.configure(text=f"Перенесено задач: {changed}.")
        except (OSError, sqlite3.Error, ValueError):
            self.day_feedback.configure(
                text="Список задач изменился или перенос не удался. Обнови страницу.")

    def tick_day_page(self) -> None:
        """Refresh only the visible planner; stop scheduling on window close."""
        if self.closed:
            return
        if self.current_page == "day":
            self.refresh_day_page()
        self.root.after(60_000, self.tick_day_page)

    def refresh_day_page(self) -> None:
        selected = self.day_tasks.curselection()
        selected_id = (self.day_task_rows[selected[0]][0]
                       if selected and selected[0] < len(self.day_task_rows) else None)
        self.day_task_rows = []
        self.day_tasks.delete(0, "end")
        self.day_rebalance_rows = []
        self.day_rebalance_date = None
        self.day_rebalance_tasks.delete(0, "end")
        self.day_progress["value"] = 0
        for value in self.day_metric_values.values():
            value.configure(text="—", fg=TEXT)
        if not may_execute("view_plan") or not may_execute("list_tasks"):
            self.day_summary.configure(text="Доступ к данным ограничен")
            sections = "Просмотр задач или расписания запрещён настройками безопасности."
        else:
            try:
                with OfflineWorkspace() as workspace:
                    tasks = workspace.list_task_details()
                    saved = workspace.latest_plan()
                    if may_execute("view_focus"):
                        focus_count, focus_seconds = workspace.focus_day_summary(date.today().isoformat())
                        week_count, week_seconds = workspace.focus_week_summary(date.today().isoformat())
                        recent_focus = workspace.recent_focus_sessions()
                        top_focus = workspace.top_focus_tasks(date.today().isoformat())
                        focus_vs_estimate = workspace.focus_estimate_comparison(date.today().isoformat())
                        focus_suggestions = workspace.focus_duration_recommendations(date.today().isoformat())
                        focus_week_days = workspace.focus_last_seven_days(date.today().isoformat())
                        workload = workspace.day_workload_snapshot(date.today().isoformat())
                        rebalance = workspace.suggest_day_rebalance(date.today().isoformat())
                    else:
                        focus_count, focus_seconds = 0, 0
                        week_count, week_seconds = 0, 0
                        recent_focus = []
                        top_focus = []
                        focus_vs_estimate = []
                        focus_suggestions = []
                        focus_week_days = []
                        workload = None
                        rebalance = None
                now = datetime.now()
                if rebalance is not None and rebalance[1]:
                    self.day_rebalance_date = now.date().isoformat()
                    self.day_rebalance_rows = list(rebalance[1])
                    for task_id, title, minutes, priority in self.day_rebalance_rows:
                        badge = "Низкий" if priority == "low" else "Обычный"
                        self.day_rebalance_tasks.insert(
                            "end", f"#{task_id} · {title[:65]} · {minutes} мин · {badge}"
                        )
                summary, status, tasks_text, timeline = build_day_overview(
                    tasks, saved, now=now)
                relevant = [item for item in tasks if item[4] and item[4] <= now.date().isoformat()]
                completed = sum(1 for item in relevant if item[2])
                self.day_progress["value"] = 100 * completed / len(relevant) if relevant else 0
                open_tasks = sorted(
                    (item for item in relevant if not item[2]),
                    key=lambda item: (item[4], {"high": 0, "normal": 1, "low": 2}.get(item[3], 1), item[0]),
                )[:12]
                self.day_task_rows = [(item[0], item[1]) for item in open_tasks]
                for index, item in enumerate(open_tasks):
                    task_id, title, _, priority, due_date = item
                    overdue = due_date < now.date().isoformat()
                    badge = "⚠ ПРОСРОЧЕНО" if overdue else ("● СРОЧНО" if priority == "high" else "· Сегодня")
                    self.day_tasks.insert("end", f"{badge}  #{task_id} · {title}")
                    if overdue:
                        self.day_tasks.itemconfig(index, fg="#ffb0a5")
                    elif priority == "high":
                        self.day_tasks.itemconfig(index, fg="#ffd38a")
                    if task_id == selected_id:
                        self.day_tasks.selection_set(index)
                if open_tasks:
                    self.day_empty_tasks.pack_forget()
                    self.day_tasks.pack(fill="x", padx=28, pady=(2, 6),
                                        before=self.focus_surface)
                else:
                    self.day_tasks.pack_forget()
                    self.day_empty_tasks.pack(fill="x", padx=28, pady=(2, 6),
                                              before=self.focus_surface)
                if self.day_rebalance_rows:
                    self.day_rebalance_section.pack(fill="x", pady=(4, 7))
                else:
                    self.day_rebalance_section.pack_forget()
                self.day_metric_values["tasks"].configure(
                    text=f"{sum(not item[2] for item in relevant)} открыто",
                    fg="#ffb0a5" if any(not item[2] and item[4] < now.date().isoformat() for item in relevant)
                    else TEXT,
                )
                self.day_metric_values["focus"].configure(
                    text=f"{focus_seconds // 3600} ч {(focus_seconds % 3600) // 60} мин",
                    fg="#79debd",
                )
                if workload is None:
                    self.day_metric_values["load"].configure(text="Нет данных")
                else:
                    total_minutes, _, unknown_tasks, typical_minutes, _ = workload
                    is_overloaded = (typical_minutes is not None and not unknown_tasks
                                     and total_minutes > typical_minutes * 1.2
                                     and total_minutes - typical_minutes >= 30)
                    self.day_metric_values["load"].configure(
                        text=f"{total_minutes // 60} ч {total_minutes % 60} мин"
                             + (" +" if unknown_tasks else ""),
                        fg="#ffb0a5" if is_overloaded else "#ffd38a" if unknown_tasks else TEXT,
                    )
                self.day_summary.configure(
                    text=f"{now:%d.%m.%Y}    ·    Выполнено {completed} из {len(relevant)}"
                         f"    ·    Фокус-сессий сегодня: {focus_count}")
                recent_lines = "\n".join(
                    f"{session_day} · #{task_id} {title[:55]} · {seconds // 60} мин. {seconds % 60} сек."
                    for task_id, title, seconds, session_day in recent_focus
                ) or "Сохранённых сессий пока нет."
                max_focus = max((seconds for _, _, _, seconds in top_focus), default=0)
                top_lines = "\n".join(
                    f"#{task_id} {title[:35]} · "
                    f"{seconds // 3600} ч {(seconds % 3600) // 60} мин · "
                    f"{sessions} сесс.\n"
                    f"{'▰' * max(1, round(seconds * 12 / max_focus))}"
                    for task_id, title, sessions, seconds in top_focus
                ) or "Пока нет сохранённых фокус-сессий за неделю."
                estimate_lines = "\n".join(
                    f"#{task_id} {title[:35]} · оценка {estimate} мин / "
                    f"факт {actual // 60} мин · "
                    f"{'+' if actual > estimate * 60 else '−' if actual < estimate * 60 else '='}"
                    f"{abs(actual - estimate * 60) // 60} мин"
                    for task_id, title, estimate, actual in focus_vs_estimate
                ) or "Сегодня нет завершённых сессий по задачам с оценкой времени."
                suggestions_text = "\n".join(
                    f"#{task_id} {title[:35]} · оценка {estimate} мин → "
                    f"ориентир {suggested} мин/день (дней с работой: {days})"
                    for task_id, title, estimate, suggested, days in focus_suggestions
                ) or "Недостаточно истории для надёжных подсказок."
                week_max = max((seconds for _, seconds in focus_week_days), default=0)
                weekdays = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
                week_chart = "\n".join(
                    f"{weekdays[date.fromisoformat(day).weekday()]} {day[5:]}  "
                    f"{'▰' * max(1, round(seconds * 12 / week_max)) if seconds else '·'} "
                    f"{seconds // 3600} ч {(seconds % 3600) // 60} мин"
                    for day, seconds in focus_week_days
                ) if focus_week_days else "Статистика недоступна."
                if workload is None:
                    workload_text = "Оценка нагрузки недоступна."
                else:
                    minutes, known_tasks, unknown_tasks, typical, active_days = workload
                    workload_text = (
                        f"Срочные и просроченные открытые задачи: "
                        f"{minutes // 60} ч {minutes % 60} мин "
                        f"(с оценкой: {known_tasks}, без оценки: {unknown_tasks})."
                    )
                    if typical is None:
                        workload_text += "\nПока недостаточно истории для сравнения (нужно 3 дня активности)."
                    else:
                        workload_text += (
                            f"\nТипичное сохранённое фокус-время: "
                            f"{typical // 60} ч {typical % 60} мин/день "
                            f"(дней: {active_days})."
                        )
                        if unknown_tasks:
                            workload_text += "\nЧасть задач без оценки; полная нагрузка неизвестна."
                        elif minutes > typical * 1.2 and minutes - typical >= 30:
                            workload_text += "\n⚠ Возможно, день перегружен. Проверь приоритеты и перерывы."
                        else:
                            workload_text += "\nПо сохранённым данным явного превышения не видно."
                if rebalance is None:
                    rebalance_text = "Предложения недоступны."
                else:
                    excess, candidates, remaining = rebalance
                    if not excess:
                        rebalance_text = "Сейчас нет оснований предлагать перенос."
                    elif not candidates:
                        rebalance_text = "Перегрузка есть, но подходящих несрочных задач на сегодня нет."
                    else:
                        rebalance_text = "\n".join(
                            f"• #{task_id} {title[:40]} · {minutes} мин · "
                            f"{'низкий' if priority == 'low' else 'обычный'} приоритет"
                            for task_id, title, minutes, priority in candidates
                        )
                        rebalance_text += (
                            f"\nИзбыток оценки над обычным фокус-временем: {excess} мин."
                            "\nЭто лишь предложение. Сроки задач не изменены."
                        )
                        if remaining:
                            rebalance_text += f"\nОстанется нераспределённым: {remaining} мин."
                sections = (summary + "\n\nСЕЙЧАС\n" + status +
                            "\n\nОЦЕНКА НАГРУЗКИ · ТОЛЬКО ПОДСКАЗКА\n" + workload_text +
                            "\n\nВОЗМОЖНЫЙ ПЕРЕНОС · БЕЗ ИЗМЕНЕНИЙ\n" + rebalance_text +
                            "\n\nБЛИЖАЙШИЕ ЗАДАЧИ\n" + tasks_text +
                            "\n\nВРЕМЕННАЯ ШКАЛА\n" + timeline +
                            "\n\nФОКУС ЗА 7 ДНЕЙ\n" +
                            f"{week_seconds // 3600} ч {(week_seconds % 3600) // 60} мин · "
                            f"сессий: {week_count}\n" +
                            week_chart +
                            "\n\nПЛАН И ФАКТ ПО ЗАДАЧАМ СЕГОДНЯ\n" + estimate_lines +
                            "\n\nПОДСКАЗКИ ПО ВРЕМЕНИ · БЕЗ ИЗМЕНЕНИЯ ЗАДАЧ\n" + suggestions_text +
                            "\n\nТОП ЗАДАЧ ПО ВРЕМЕНИ (7 ДНЕЙ)\n" + top_lines +
                            "\n\nПОСЛЕДНИЕ СЕССИИ\n" + recent_lines)
            except (OSError, sqlite3.Error, ValueError):
                self.day_summary.configure(text="Не удалось загрузить данные")
                sections = "Проверь локальное хранилище задач."
        self.day_text.configure(state="normal")
        self.day_text.delete("1.0", "end")
        self.day_text.insert("1.0", sections)
        for index, line in enumerate(sections.splitlines(), start=1):
            tag = ("active_block" if line.startswith("▶  ") else
                   "past_block" if line.startswith("✓  ") else
                   "future_block" if line.startswith("○  ") else None)
            if tag:
                self.day_text.tag_add(tag, f"{index}.0", f"{index}.end")
        self.day_text.configure(state="disabled")
