"""Local command dispatch and model generation requests."""
import time
import sqlite3
from datetime import date, timedelta
from tkinter import messagebox
from offline_workspace import OfflineWorkspace
from memory_suggestions import proposed_memory
from local_commands import parse_local_command
from local_action_policy import may_execute
from task_overview import filtered_tasks, describe_task
from task_planner import build_task_plan, build_day_parts, build_time_budget_plan
from task_scheduler import build_timed_schedule, describe_current_slot, shift_saved_schedule, build_remaining_day_schedule
from desktop_theme import ACCENT, TONES


class ChatCommands:
    def send_event(self, event) -> str:
        self.send()
        return "break"

    def send(self) -> None:
        if self.busy or self.closed:
            return
        question = self.input.get("1.0", "end-1c").strip()
        if not question:
            return
        command = parse_local_command(question)
        if command is not None:
            self.input.delete("1.0", "end")
            self.append("Ты", question, "user")
            if command[0] == "save_note":
                approved = messagebox.askyesno(
                    "Сохранить заметку?",
                    "Добавить заметку в локальную базу Sherlock AI?\n\n" + command[1][:500],
                    parent=self.root,
                )
                if not may_execute("save_note", confirmed=approved):
                    self.append("Sherlock AI", "Заметка не сохранена.", "assistant")
                    return
                try:
                    with OfflineWorkspace() as workspace:
                        workspace.add_note(command[1])
                    if self.workspace_panel is not None:
                        self.workspace_panel.refresh()
                    self.append("Sherlock AI", "Заметка сохранена локально. Посмотреть её можно в разделе «Заметки».", "assistant")
                except (OSError, sqlite3.Error, ValueError):
                    self.append("Sherlock AI", "Не удалось сохранить заметку.", "assistant")
                return
            if command[0] == "snooze_reminder":
                task_id, minutes = command[1]
                try:
                    with OfflineWorkspace() as workspace:
                        task = next((entry for entry in workspace.list_task_details()
                                     if entry[0] == task_id), None)
                    if task is None:
                        self.append("Sherlock AI", f"Задача #{task_id} не найдена.", "assistant")
                    elif task[2]:
                        self.append("Sherlock AI", f"Задача #{task_id} уже выполнена.", "assistant")
                    elif not task[4]:
                        self.append("Sherlock AI", "У этой задачи нет срока — напоминание пока не назначено.", "assistant")
                    else:
                        approved = messagebox.askyesno(
                            "Отложить напоминание?",
                            f"Задача #{task_id}: {task[1]}\n\nОтложить на {minutes} мин.?",
                            parent=self.root,
                        )
                        if may_execute("snooze_reminder", confirmed=approved):
                            self.reminder_tracker.snooze([task_id], minutes=minutes)
                            self.append("Sherlock AI",
                                        f"Напоминание о задаче #{task_id} отложено на {minutes} мин.",
                                        "assistant")
                        else:
                            self.append("Sherlock AI", "Напоминание не изменено.", "assistant")
                except (OSError, sqlite3.Error, ValueError):
                    self.append("Sherlock AI", "Не удалось отложить напоминание.", "assistant")
                return
            if command[0] == "set_task_estimate":
                task_id, minutes = command[1]
                try:
                    with OfflineWorkspace() as workspace:
                        task = next((item for item in workspace.list_task_details() if item[0] == task_id), None)
                        if task is None:
                            self.append("Sherlock AI", f"Задача #{task_id} не найдена.", "assistant")
                        else:
                            approved = messagebox.askyesno(
                                "Изменить длительность?",
                                f"Задача #{task_id}: {task[1]}\nОценка: {minutes} мин.\n\nСохранить?",
                                parent=self.root,
                            )
                            if may_execute("update_task", confirmed=approved):
                                workspace.update_task_estimate(task_id, minutes)
                                self.append("Sherlock AI", f"Длительность задачи #{task_id}: ~{minutes} мин.", "assistant")
                            else:
                                self.append("Sherlock AI", "Оценка длительности не изменена.", "assistant")
                    if self.workspace_panel is not None:
                        self.workspace_panel.refresh()
                except (OSError, sqlite3.Error, ValueError):
                    self.append("Sherlock AI", "Не удалось сохранить длительность задачи.", "assistant")
                return
            if command[0] == "defer_nonurgent":
                try:
                    today = date.today().isoformat()
                    with OfflineWorkspace() as workspace:
                        candidates = workspace.nonurgent_tasks_due(today)
                    if not candidates:
                        self.append("Sherlock AI",
                                    "Нет незавершённых несрочных задач со сроком на сегодня. "
                                    "Просроченные задачи и задачи без срока не затронуты.",
                                    "assistant")
                        return
                    total_candidates = len(candidates)
                    candidates = candidates[:10]  # Every affected task must fit in the confirmation dialog.
                    next_day = (date.today() + timedelta(days=1)).isoformat()
                    preview = "\n".join(f"#{task_id} · {title[:100]}" for task_id, title in candidates)
                    approved = messagebox.askyesno(
                        "Перенести задачи?",
                        f"Перенести {len(candidates)} несрочных задач с {today} на {next_day}?\n\n" +
                        preview + (f"\n\nПоказаны первые 10 из {total_candidates}. Остальные можно перенести повторной командой." if total_candidates > 10 else "") +
                        "\n\nВысокоприоритетные и просроченные задачи останутся без изменений.",
                        parent=self.root,
                    )
                    if not may_execute("update_task", confirmed=approved):
                        self.append("Sherlock AI", "Перенос отменён, задачи не изменены.", "assistant")
                        return
                    with OfflineWorkspace() as workspace:
                        count = workspace.defer_nonurgent_tasks(today, [item[0] for item in candidates])
                    self.append("Sherlock AI",
                                f"Перенесено задач: {count}. Новый срок: {next_day}.",
                                "assistant")
                except (OSError, sqlite3.Error, ValueError) as exc:
                    self.append("Sherlock AI", "Не удалось перенести задачи: " + str(exc), "assistant")
                return
            if command[0] == "plan_remaining":
                if not may_execute("list_tasks"):
                    self.append("Sherlock AI", "Просмотр задач запрещён настройками безопасности.", "assistant")
                    return
                try:
                    with OfflineWorkspace() as workspace:
                        tasks = workspace.list_task_estimates()
                    plan = build_remaining_day_schedule(tasks, command[1])
                    self.pending_schedule = (date.today().isoformat(), plan)
                    self.append("Планировщик", plan, "assistant")
                except (OSError, sqlite3.Error, ValueError) as exc:
                    self.append("Sherlock AI", "Не удалось распланировать оставшееся время: " + str(exc), "assistant")
                return
            if command[0] == "delay_schedule":
                if not may_execute("view_plan"):
                    self.append("Sherlock AI", "Просмотр расписания запрещён настройками безопасности.", "assistant")
                    return
                try:
                    with OfflineWorkspace() as workspace:
                        saved = workspace.latest_plan()
                    if not saved:
                        self.append("Sherlock AI", "Сначала составь и сохрани расписание на сегодня.", "assistant")
                        return
                    preview = shift_saved_schedule(saved[2], saved[1], command[1])
                    self.pending_schedule = (date.today().isoformat(), preview)
                    self.append("Планировщик", preview, "assistant")
                except (OSError, sqlite3.Error, ValueError) as exc:
                    self.append("Sherlock AI", "Не удалось пересчитать расписание: " + str(exc), "assistant")
                return
            if command[0] == "current_schedule_slot":
                if not may_execute("view_plan"):
                    self.append("Sherlock AI", "Просмотр расписания запрещён настройками безопасности.", "assistant")
                    return
                try:
                    with OfflineWorkspace() as workspace:
                        saved = workspace.latest_plan()
                    result = (describe_current_slot(saved[2], saved[1]) if saved else
                              "Сохранённых расписаний пока нет. Сначала составь и сохрани план на сегодня.")
                    self.append("Планировщик", result, "assistant")
                except (OSError, sqlite3.Error, ValueError):
                    self.append("Sherlock AI", "Не удалось определить текущую задачу.", "assistant")
                return
            if command[0] == "list_saved_schedules":
                if not may_execute("view_plan"):
                    self.append("Sherlock AI", "Просмотр планов запрещён настройками безопасности.", "assistant")
                    return
                try:
                    with OfflineWorkspace() as workspace:
                        plans = workspace.list_saved_plans()
                    history = ("Последние сохранённые расписания:\n" +
                               "\n".join(f"#{plan_id} · {plan_date} · сохранено {created_at}"
                                         for plan_id, plan_date, created_at in plans) +
                               "\n\nЧтобы открыть, напиши: «Открой расписание #N».")
                    self.append("История расписаний",
                                history if plans else "Пока нет сохранённых расписаний.",
                                "assistant")
                except (OSError, sqlite3.Error, ValueError):
                    self.append("Sherlock AI", "Не удалось загрузить историю расписаний.", "assistant")
                return
            if command[0] == "open_saved_schedule":
                if not may_execute("view_plan"):
                    self.append("Sherlock AI", "Просмотр плана запрещён настройками безопасности.", "assistant")
                    return
                try:
                    with OfflineWorkspace() as workspace:
                        saved = workspace.get_saved_plan(command[1])
                    self.append("Сохранённый план",
                                saved[2] if saved else f"Расписание #{command[1]} не найдено.",
                                "assistant")
                except (OSError, sqlite3.Error, ValueError):
                    self.append("Sherlock AI", "Не удалось открыть расписание.", "assistant")
                return
            if command[0] == "show_saved_schedule":
                if not may_execute("view_plan"):
                    self.append("Sherlock AI", "Просмотр плана запрещён настройками безопасности.", "assistant")
                    return
                try:
                    with OfflineWorkspace() as workspace:
                        saved = workspace.latest_plan()
                    self.append("Сохранённый план",
                                saved[2] if saved else "Пока нет сохранённого расписания.",
                                "assistant")
                except (OSError, sqlite3.Error):
                    self.append("Sherlock AI", "Не удалось открыть сохранённый план.", "assistant")
                return
            if command[0] == "save_schedule":
                if self.pending_schedule is None:
                    self.append("Sherlock AI", "Сначала составь расписание с указанием времени начала.", "assistant")
                    return
                plan_date, content = self.pending_schedule
                approved = messagebox.askyesno(
                    "Сохранить расписание?",
                    "Сохранить последнее предложенное расписание в локальной базе?\n\n" + content[:500],
                    parent=self.root,
                )
                if not may_execute("save_plan", confirmed=approved):
                    self.append("Sherlock AI", "Расписание не сохранено.", "assistant")
                    return
                try:
                    with OfflineWorkspace() as workspace:
                        plan_id = workspace.save_plan(plan_date, content)
                    self.pending_schedule = None
                    self.append("Sherlock AI",
                                f"Расписание сохранено локально (план #{plan_id}). Его можно открыть командой «Покажи сохранённое расписание».",
                                "assistant")
                except (OSError, sqlite3.Error, ValueError):
                    self.append("Sherlock AI", "Не удалось сохранить расписание.", "assistant")
                return
            if command[0] == "timed_schedule":
                if not may_execute("list_tasks"):
                    self.append("Sherlock AI", "Просмотр задач запрещён настройками безопасности.", "assistant")
                    return
                try:
                    with OfflineWorkspace() as workspace:
                        plan = build_timed_schedule(workspace.list_task_estimates(), *command[1])
                    self.pending_schedule = (date.today().isoformat(), plan)
                    self.append("Планировщик", plan, "assistant")
                except (OSError, sqlite3.Error, ValueError) as exc:
                    self.append("Sherlock AI", "Не удалось составить расписание: " + str(exc), "assistant")
                return
            if command[0] == "plan_budget":
                if not may_execute("list_tasks"):
                    self.append("Sherlock AI", "Просмотр задач запрещён настройками безопасности.", "assistant")
                    return
                try:
                    with OfflineWorkspace() as workspace:
                        plan = build_time_budget_plan(workspace.list_task_estimates(), command[1])
                    self.append("Планировщик", plan, "assistant")
                except (OSError, sqlite3.Error, ValueError):
                    self.append("Sherlock AI", "Не удалось составить план по времени.", "assistant")
                return
            if command[0] in ("plan_today", "plan_week", "plan_day_parts"):
                if not may_execute("list_tasks"):
                    self.append("Sherlock AI", "Просмотр задач запрещён настройками безопасности.", "assistant")
                    return
                try:
                    with OfflineWorkspace() as workspace:
                        entries = workspace.list_task_details()
                        plan = (build_day_parts(entries) if command[0] == "plan_day_parts" else
                                build_task_plan(entries, period="today" if command[0] == "plan_today" else "week"))
                    self.append("Планировщик", plan, "assistant")
                except (OSError, sqlite3.Error, ValueError):
                    self.append("Sherlock AI", "Не удалось составить план задач.", "assistant")
                return
            if command[0] in ("create_task", "list_tasks", "tasks_today", "tasks_overdue", "complete_task", "set_task_due", "set_task_priority"):
                try:
                    with OfflineWorkspace() as workspace:
                        if command[0] in ("list_tasks", "tasks_today", "tasks_overdue"):
                            if may_execute("list_tasks"):
                                entries = workspace.list_task_details()
                                labels = {"list_tasks": "Твои задачи",
                                          "tasks_today": "Задачи на сегодня",
                                          "tasks_overdue": "Просроченные задачи"}
                                if command[0] != "list_tasks":
                                    category = "today" if command[0] == "tasks_today" else "overdue"
                                    entries = filtered_tasks(entries, category)
                                lines = [describe_task(item) for item in entries[:30]]
                                self.append("Sherlock AI", labels[command[0]] + ":\n" +
                                            ("\n".join(lines) if lines else "Задач нет."),
                                            "assistant")
                        elif command[0] == "create_task":
                            confirmed = messagebox.askyesno(
                                "Добавить задачу?",
                                "Сохранить задачу в локальной базе?\n\n" + command[1][:300],
                                parent=self.root,
                            )
                            if may_execute("create_task", confirmed=confirmed):
                                task_id = workspace.add_task(command[1])
                                self.append("Sherlock AI", "Создана задача #{}: {}".format(task_id, command[1]), "assistant")
                            else:
                                self.append("Sherlock AI", "Задача не создана.", "assistant")
                        elif command[0] in ("set_task_due", "set_task_priority"):
                            task_id, value = command[1]
                            target = next((item for item in workspace.list_task_details() if item[0] == task_id), None)
                            if target is None:
                                self.append("Sherlock AI", "Задача #{} не найдена.".format(task_id), "assistant")
                            else:
                                priority = target[3]
                                due_date = target[4]
                                if command[0] == "set_task_due":
                                    due_date = value
                                    label = "Срок: " + value
                                else:
                                    priority = {"низкий": "low", "обычный": "normal", "высокий": "high"}[value]
                                    label = "Приоритет: " + value
                                # Validate the date and priority before requesting user consent.
                                workspace._validate_task_meta(priority, due_date)
                                approved = messagebox.askyesno(
                                    "Изменить задачу?",
                                    "Задача #{}: {}\n\n{}\n\nПрименить изменение?".format(
                                        task_id, target[1], label),
                                    parent=self.root,
                                )
                                if may_execute("update_task", confirmed=approved):
                                    workspace.update_task_details(task_id, priority, due_date)
                                    self.append("Sherlock AI", "Задача #{} обновлена: {}".format(task_id, label), "assistant")
                                else:
                                    self.append("Sherlock AI", "Задача не изменена.", "assistant")
                        else:
                            target = next((item for item in workspace.list_tasks() if item[0] == command[1]), None)
                            if target is None:
                                self.append("Sherlock AI", "Задача #{} не найдена.".format(command[1]), "assistant")
                            elif target[2]:
                                self.append("Sherlock AI", "Задача #{} уже выполнена.".format(command[1]), "assistant")
                            else:
                                confirmed = messagebox.askyesno(
                                    "Завершить задачу?",
                                    "Отметить выполненной задачу #{}?\n\n{}".format(target[0], target[1]),
                                    parent=self.root,
                                )
                                if may_execute("complete_task", confirmed=confirmed) and workspace.complete_task(target[0]):
                                    self.append("Sherlock AI", "Задача #{} выполнена.".format(target[0]), "assistant")
                                else:
                                    self.append("Sherlock AI", "Задача не изменена.", "assistant")
                    if self.workspace_panel is not None:
                        self.workspace_panel.refresh()
                except (OSError, sqlite3.Error, ValueError):
                    self.append("Sherlock AI", "Не удалось выполнить действие с задачами.", "assistant")
                return
            if not self.search_folder:
                self.append("Sherlock AI", "Сначала выбери папку в разделе «Файлы» → «Папка…».", "assistant")
                self.show_page("tools")
                return
            if self.searching:
                self.append("Sherlock AI", "Поиск уже выполняется. Дождись его завершения.", "assistant")
                return
            if command[0] == "recent" and may_execute("recent_files"):
                self.start_recent_files(command_question=question)
            elif command[0] == "search" and may_execute("search_files"):
                self.search_query.delete(0, "end")
                self.search_query.insert(0, command[1])
                self.start_folder_search(command_question=question, command_query=command[1])
            else:
                self.append("Sherlock AI", "Действие запрещено настройками безопасности.", "assistant")
            return
        model = self.model_choice.get()
        if model != "Авто" and model not in self.model_picker["values"]:
            self.status.configure(text="Выбранная модель не установлена на этом компьютере.")
            return
        self.input.delete("1.0", "end")
        self.append("Ты", question, "user")
        if question.lower().lstrip().startswith("запомни"):
            fact = proposed_memory(question)
            if fact is None:
                self.append("Sherlock AI",
                            "Не сохранил. Напиши «Запомни, что ...» без паролей, кодов и других секретов (до 500 символов).",
                            "assistant")
                return
            if not messagebox.askyesno("Сохранить в память?",
                                        f"Сохранить этот факт только на компьютере?\n\n{fact}",
                                        parent=self.root):
                self.append("Sherlock AI", "Хорошо, ничего не сохраняю.", "assistant")
                return
            try:
                with OfflineWorkspace() as workspace:
                    workspace.add_memory(fact)
                if self.workspace_panel is not None:
                    self.workspace_panel.refresh()
                self.append("Sherlock AI", "Сохранил в память. Это можно изменить или удалить в разделе «Память».",
                            "assistant")
            except (OSError, sqlite3.Error, ValueError):
                self.append("Sherlock AI", "Не удалось сохранить факт в локальной памяти.", "assistant")
            return
        history = self.session.snapshot()
        try:
            with OfflineWorkspace() as workspace:
                facts = [content for _id, content in workspace.list_memories()[:50]]
        except (OSError, sqlite3.Error):
            facts = []
        tone = TONES[self.tone.get()]
        self.set_generating(True)
        self.stream_has_chunks = False
        self.append_stream_start()
        self.started_at = time.monotonic()
        self.activity.configure(text="Готовлю ответ…", fg=ACCENT)
        self.status.configure(text="Sherlock AI думает…")
        self.operations.begin("generation")
        try:
            self.generation_worker.start(
                question,
                history,
                tone,
                None if model == "Авто" else model,
                self.performance.get(),
                facts,
            )
        except Exception:
            self.operations.finish("generation")
            self.set_generating(False)
            self.activity.configure(text="Не удалось запустить генерацию", fg="#f6b7a2")
            self.status.configure(text="Не удалось запустить локальную модель. Попробуй ещё раз.")
