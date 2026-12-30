"""Sherlock AI desktop lifecycle and event routing."""
import os
from pathlib import Path
import time
import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from offline_workspace_app import WorkspaceWindow
from offline_workspace import OfflineWorkspace
from task_daily_briefing import build_daily_briefing
from focus_session import FocusSession
from task_reminders import ReminderTracker
from desktop_logic import ConversationSession, context_window, conversation_title
from desktop_settings import desktop_window_metrics, load_desktop_settings
from desktop_generation import GenerationWorker
from desktop_events import DesktopEventBus, OperationRegistry
from desktop_tasks import DesktopTaskManager
from desktop_diagnostics import configure_diagnostics, install_exception_hooks, safe_exception_summary, shutdown_diagnostics, write_support_report
import logging
from local_ai import selected_model, installed_models, refresh_model_catalog
from desktop_theme import BACKGROUND, SURFACE, INPUT, TEXT, MUTED, ACCENT
from desktop_shell import DesktopShell, DEFAULT_HINT
from desktop_day import DayPage
from desktop_files import FilesPage
from desktop_preferences import PreferencesPage
from desktop_commands import ChatCommands
from desktop_telegram import TelegramPage
from desktop_smoke import run_self_test, run_gui_self_test


class SherlockDesktop(DesktopShell, DayPage, FilesPage, PreferencesPage, ChatCommands):
    def __init__(self, root: tk.Tk, diagnostics_log_path=None):
        self.root = root
        self.logger = logging.getLogger("sherlock_ai")
        self.diagnostics_log_path = Path(diagnostics_log_path) if diagnostics_log_path else None
        self.root.report_callback_exception = self._report_tk_exception
        self.session = ConversationSession()
        self.events = DesktopEventBus()
        self.operations = OperationRegistry()
        self.tasks = DesktopTaskManager()
        self.generation_worker = GenerationWorker(self.events)
        self.busy = False
        self.closed = False
        self.closing = False
        self.workspace_panel = None
        self.full_history = []
        self.selected_file_excerpt = ""
        self.selected_file_name = ""
        self.search_folder = ""
        self.searching = False
        self.pending_schedule = None
        self.current_page = "chat"
        self.focus_session = FocusSession()
        self.focus_target_minutes = None
        self.reminder_popup = None
        self.model_config_path = Path(os.getenv("LOCALAPPDATA") or (Path.home() / ".sherlock_ai")) / "SherlockAI" / "desktop_settings.json"
        self.settings = load_desktop_settings(self.model_config_path)
        self.reminder_tracker = ReminderTracker(self.model_config_path.parent / "shown_reminders.json")
        self.reminders_enabled = tk.BooleanVar(value=self.load_reminders_enabled())
        self.reminder_time = tk.StringVar(value=self.load_reminder_time())
        self.model_choice = tk.StringVar(value=self.load_model_choice())
        self.performance = tk.StringVar(value=self.load_performance())
        root.title("Sherlock AI — личный помощник")
        screen_width = root.winfo_screenwidth()
        screen_height = root.winfo_screenheight()
        initial_size, minimum_size = desktop_window_metrics(screen_width, screen_height)
        root.geometry(f"{initial_size[0]}x{initial_size[1]}")
        root.minsize(*minimum_size)
        root.configure(bg=BACKGROUND)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.build_shell()
        self.build_day()
        self.build_files()
        self.build_preferences()
        self.build_chat()
        self.telegram = TelegramPage(self)
        self.pages = {"chat": self.chat_page, "day": self.day_page,
                      "settings": self.settings_page, "tools": self.tools_page,
                      "telegram": self.telegram.page}
        self.scroll_regions = {"day": self.day_canvas, "settings": self.settings_canvas,
                               "telegram": self.telegram.canvas}
        self.show_daily_briefing()
        self.root.after(100, self.poll)
        self.root.after(60_000, self.check_reminders)
        self.root.after(60_000, self.tick_day_page)
        self.root.after(1000, self.tick_focus)
        self.operations.begin("model_check")
        self.tasks.start("model-check", self.check_model, on_error=self._on_background_task_error)
        self.input.focus_set()
        self.root.bind("<Configure>", self.on_window_resize)
        self.root.bind_all("<MouseWheel>", self.on_mouse_wheel, add="+")
        self.root.after_idle(lambda: self.update_navigation_layout(self.root.winfo_width()))

        for sequence in ("<Button-4>", "<Button-5>"):
            self.root.bind_all(sequence, self.on_mouse_wheel, add="+")

    def show_daily_briefing(self) -> None:
        """Show only locally stored urgent tasks; startup must survive a DB error."""
        try:
            with OfflineWorkspace() as workspace:
                briefing = build_daily_briefing(workspace.list_task_details())
        except (OSError, sqlite3.Error, ValueError):
            return
        if briefing:
            self.append("План на день", briefing, "assistant")

    def check_reminders(self) -> None:
        """Read local tasks once per minute while the application is open."""
        if self.closed:
            return
        if self.reminders_enabled.get() and time.strftime("%H:%M") >= self.reminder_time.get():
            try:
                with OfflineWorkspace() as workspace:
                    notice = self.reminder_tracker.due_messages(workspace.list_task_details())
            except (OSError, sqlite3.Error, ValueError):
                notice = ""
            if notice:
                self.append("Напоминание", notice, "assistant")
                self.show_reminder_popup(notice, tuple(self.reminder_tracker.last_displayed_ids))
        self.root.after(60_000, self.check_reminders)

    def show_reminder_popup(self, notice: str, task_ids: tuple) -> None:
        """Small in-app desktop popup, without OS permissions or dependencies."""
        if self.reminder_popup is not None:
            try:
                self.reminder_popup.destroy()
            except tk.TclError:
                pass
        popup = tk.Toplevel(self.root)
        self.reminder_popup = popup
        popup.title("Sherlock AI · Напоминание")
        popup.configure(bg=SURFACE)
        popup.resizable(False, False)
        popup.attributes("-topmost", True)
        width, height = 390, 245
        x = max(0, popup.winfo_screenwidth() - width - 35)
        y = max(0, popup.winfo_screenheight() - height - 85)
        popup.geometry(f"{width}x{height}+{x}+{y}")
        tk.Label(popup, text="⏰ Sherlock AI напоминает", bg=SURFACE, fg=TEXT,
                 font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=15, pady=(13, 5))
        tk.Label(popup, text=notice[:650], bg=SURFACE, fg=TEXT, justify="left",
                 wraplength=355, font=("Segoe UI", 9)).pack(anchor="w", padx=15)
        controls = tk.Frame(popup, bg=SURFACE)
        controls.pack(side="bottom", fill="x", padx=15, pady=12)
        intervals = {"15 минут": 15, "30 минут": 30, "1 час": 60, "2 часа": 120, "4 часа": 240}
        interval_choice = tk.StringVar(popup, value="2 часа")
        interval_picker = ttk.Combobox(controls, textvariable=interval_choice, width=10,
                                       values=list(intervals), state="readonly",
                                       style="Sherlock.TCombobox")
        interval_picker.pack(side="left", padx=(0, 6))
        tk.Button(controls, text="Отложить",
                  command=lambda: self.snooze_reminder_popup(task_ids, popup, intervals[interval_choice.get()]),
                  bg=ACCENT, fg=BACKGROUND, relief="flat", padx=8).pack(side="left")
        tk.Button(controls, text="Закрыть", command=popup.destroy,
                  bg=INPUT, fg=TEXT, relief="flat", padx=8).pack(side="right")
        popup.after(30_000, lambda: popup.destroy() if popup.winfo_exists() else None)

    def snooze_reminder_popup(self, task_ids: tuple, popup: tk.Toplevel, minutes: int) -> None:
        try:
            self.reminder_tracker.snooze(task_ids, minutes=minutes)
            self.append("Sherlock AI", f"Напоминания по выбранным задачам отложены на {minutes} мин.", "assistant")
        except (OSError, ValueError):
            self.append("Sherlock AI", "Не удалось отложить напоминания.", "assistant")
        popup.destroy()


    def show_page(self, page: str) -> None:
        if page != "telegram" and self.current_page == "telegram":
            self.telegram.leave()
        self.current_page = page
        for name, button in self.nav_buttons.items():
            button.selected = name == page
            button.draw()
        for frame in self.pages.values():
            frame.pack_forget()
        if self.workspace_panel is not None:
            self.workspace_panel.window.pack_forget()
        if page in self.pages:
            if page == "day":
                self.refresh_day_page()
            if page == "telegram":
                self.telegram.enter()
            self.pages[page].pack(fill="both", expand=True)
            if page == "chat":
                self.input.focus_set()
            return
        if self.workspace_panel is None:
            workspace_frame = tk.Frame(self.content_area, bg=BACKGROUND)
            self.workspace_panel = WorkspaceWindow(workspace_frame, embedded=True,
                                                  on_open_conversation=self.open_conversation)
        self.workspace_panel.select_tab({"tasks": 0, "notes": 1, "memory": 2, "history": 3}.get(page, 0))
        self.workspace_panel.window.pack(fill="both", expand=True)

    def append(self, name: str, message: str, kind: str) -> None:
        self.set_start_screen(False)
        self.chat.configure(state="normal")
        self.chat.insert("end", name + "\n", kind)
        self.chat.insert("end", message + "\n\n")
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def append_stream_start(self) -> None:
        self.chat.configure(state="normal")
        self.chat.insert("end", "Sherlock AI\n", "assistant")
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def append_stream_chunk(self, chunk: str) -> None:
        self.chat.configure(state="normal")
        self.chat.insert("end", chunk)
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def refresh_model_list(self) -> None:
        """Rescan Ollama models in the background without freezing the interface."""
        if self.closed or self.closing or self.operations.is_active("model_check"):
            return
        self.operations.begin("model_check")
        self.refresh_models_button.configure(state="disabled")
        self.model_label.configure(text="Обновляем список моделей…")
        self.chat_model_status.configure(
            text="● Проверяем установленные модели Ollama…", fg=MUTED,
        )
        try:
            self.tasks.start(
                "model-refresh", self.check_model, refresh=True,
                on_error=self._on_background_task_error,
            )
        except RuntimeError:
            self.operations.finish("model_check")
            self.refresh_models_button.configure(state="normal")
            self.model_label.configure(text="Не удалось запустить проверку моделей.")

    def check_model(self, cancel_event=None, refresh=False) -> None:
        try:
            result, models = refresh_model_catalog() if refresh else (selected_model(), installed_models())
            if cancel_event is not None and cancel_event.is_set():
                return
            self.events.publish("model", "Модель: " + result, models)
        except Exception as exc:
            if cancel_event is None or not cancel_event.is_set():
                self.logger.warning("Ollama health check failed · %s", safe_exception_summary(exc))
                self.events.publish("model", "Ollama не готова · проверь установку и модель", [])

    def poll(self) -> None:
        if self.closed:
            return
        for event in self.events.drain(limit=100):
            try:
                if event[0] == "telegram":
                    self.telegram.handle(*event[1:])
                elif event[0] == "telegram_desk":
                    if self.telegram.desk:
                        self.telegram.desk.receive(*event[1:])
                elif event[0] == "chunk":
                    self.stream_has_chunks = True
                    self.append_stream_chunk(event[1])
                elif event[0] == "model":
                    self.operations.finish("model_check")
                    self.refresh_models_button.configure(state="normal")
                    self.model_label.configure(text=event[1])
                    model_ready = len(event) > 2 and bool(event[2])
                    self.auto_model = event[1].removeprefix("Модель: ") if model_ready else ""
                    if model_ready:
                        models = ["Авто"] + list(event[2])
                        self.model_picker["values"] = models
                        if self.model_choice.get() not in models:
                            self.model_choice.set("Авто")
                            self.save_model_choice()
                        self.update_model_caption()
                    else:
                        self.model_label.configure(fg="#f6b7a2")
                        self.chat_model_status.configure(text="●  Настроить Ollama  ›", fg="#f6b7a2")
                elif event[0] == "recent_files":
                    self.display_recent_files(event[1], event[2], event[3])
                elif event[0] == "folder_search":
                    self.display_folder_search(event[1], event[2], event[3])
                elif event[0] == "task_error":
                    self._handle_background_task_error(event[1], event[2])
                elif event[0] == "answer":
                    self.operations.finish("generation")
                    _, question, answer = event
                    cancelled = answer == "Генерация остановлена пользователем."
                    if cancelled:
                        self.append_stream_chunk("\n[Генерация остановлена] " if self.stream_has_chunks else answer)
                    else:
                        if not self.stream_has_chunks or answer.startswith(("Ошибка генерации", "Локальная модель недоступна", "Не удалось получить ответ")):
                            if self.stream_has_chunks:
                                self.append_stream_chunk("\n[Ответ прервался] ")
                            self.append_stream_chunk(answer)
                        if self.session.record(question, answer):
                            self.full_history.extend(({"role": "user", "content": question},
                                                      {"role": "assistant", "content": answer}))
                            self.full_history = self.full_history[-200:]
                    self.append_stream_chunk("\n\n")
                    self.set_generating(False)
                    self.activity.configure(text="")
                    self.status.configure(text="Генерация остановлена · частичный ответ не сохранён" if cancelled
                                          else "Ctrl+Enter — отправить · История только в памяти окна")
            except Exception as exc:
                self.logger.error(
                    "UI event handler failed · event=%s · %s",
                    event[0] if isinstance(event, tuple) and event else "unknown",
                    safe_exception_summary(exc),
                )
                self._handle_event_error(event, exc)
        if self.busy:
            elapsed = int(time.monotonic() - self.started_at)
            self.activity.configure(text=f"Генерация · {elapsed} с")
        self.root.after(100, self.poll)

    def _on_background_task_error(self, task, error) -> None:
        """Worker-thread callback: log a sanitized summary and notify the UI."""
        self.logger.error(
            "Background task failed · task=%s · %s",
            task.name, safe_exception_summary(error),
        )
        self.events.publish("task_error", task.name, safe_exception_summary(error))

    def _handle_background_task_error(self, task_name: str, message: str) -> None:
        if task_name in {"model-check", "model-refresh"}:
            self.operations.finish("model_check")
            self.refresh_models_button.configure(state="normal")
            self.chat_model_status.configure(text="● Ошибка проверки Ollama", fg="#f6b7a2")
        elif task_name in {"folder-search", "recent-files"}:
            self.operations.finish("file_search")
            self.searching = False
            self.search_button.configure(state="normal")
            self.recent_button.configure(state="normal")
            self.search_details.configure(text="Фоновая задача завершилась с ошибкой: " + message)
        self.status.configure(text="Фоновая задача завершилась с ошибкой. Можно повторить операцию.")

    def _handle_event_error(self, event, error=None) -> None:
        """Restore operation state if a UI event handler unexpectedly fails."""

        kind = event[0] if isinstance(event, tuple) and event else "unknown"
        if kind == "answer":
            self.operations.finish("generation")
            self.set_generating(False)
            self.activity.configure(text="Не удалось обработать ответ", fg="#f6b7a2")
        elif kind in {"recent_files", "folder_search"}:
            self.operations.finish("file_search")
            self.searching = False
            self.search_button.configure(state="normal")
            self.recent_button.configure(state="normal")
            self.search_details.configure(text="Не удалось обработать результат. Повтори операцию.")
        elif kind == "model":
            self.operations.finish("model_check")
            self.refresh_models_button.configure(state="normal")
            self.chat_model_status.configure(text="● Не удалось проверить Ollama", fg="#f6b7a2")
        self.status.configure(text="Произошла внутренняя ошибка обработки события. Можно продолжить работу.")

    def _report_tk_exception(self, exc_type, exc_value, _traceback) -> None:
        """Tkinter callback exception hook; never log widget contents or locals."""
        self.logger.error(
            "Tk callback failed · %s",
            safe_exception_summary(exc_value),
        )
        if not self.closed and not self.closing:
            try:
                self.status.configure(text="Внутренняя ошибка интерфейса записана в журнал.")
            except tk.TclError:
                pass

    def export_diagnostics(self) -> None:
        """Let the user explicitly choose where to save a sanitized support report."""
        if self.diagnostics_log_path is None:
            self.status.configure(text="Журнал диагностики пока недоступен.")
            return
        destination = filedialog.asksaveasfilename(
            parent=self.root,
            title="Сохранить диагностический отчёт",
            defaultextension=".json",
            initialfile="SherlockAI-diagnostics.json",
            filetypes=[("Отчёт диагностики", "*.json")],
        )
        if not destination:
            return
        try:
            write_support_report(destination, self.diagnostics_log_path)
        except (OSError, ValueError) as exc:
            self.logger.error("Could not export diagnostics · %s", safe_exception_summary(exc))
            messagebox.showerror(
                "Не удалось сохранить отчёт",
                "Проверь доступ к выбранной папке и попробуй ещё раз.",
                parent=self.root,
            )
            return
        self.status.configure(text="Диагностический отчёт сохранён.")
        messagebox.showinfo(
            "Отчёт готов",
            "Отчёт сохранён. Перед отправкой проверь его содержимое.",
            parent=self.root,
        )

    def save_conversation(self) -> None:
        if self.busy:
            self.status.configure(text="Дождись завершения ответа перед сохранением.")
            return
        if not self.full_history:
            self.status.configure(text="Пока нет завершённых сообщений для сохранения.")
            return
        title = conversation_title(self.full_history)
        try:
            with OfflineWorkspace() as workspace:
                workspace.save_conversation(title, self.full_history)
            if self.workspace_panel is not None:
                self.workspace_panel.refresh()
            self.status.configure(text="Диалог сохранён локально · открыть можно в разделе «История»")
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.logger.error("Could not save conversation · %s", safe_exception_summary(exc))
            self.status.configure(text="Не удалось сохранить диалог.")

    def open_conversation(self, messages: list[dict[str, str]]) -> None:
        if self.busy:
            self.status.configure(text="Дождись ответа перед открытием другого диалога.")
            return
        self.full_history = [dict(item) for item in messages]
        self.session.history = context_window(messages)
        self.chat.configure(state="normal")
        self.chat.delete("1.0", "end")
        self.chat.configure(state="disabled")
        for item in messages:
            self.append("Ты" if item["role"] == "user" else "Sherlock AI",
                        item["content"], item["role"])
        self.show_page("chat")
        self.status.configure(text="Сохранённый диалог открыт · изменения не сохраняются автоматически")

    def clear(self) -> None:
        if self.busy:
            self.status.configure(text="Дождись ответа перед очисткой.")
            return
        self.session.clear()
        self.full_history.clear()
        self.chat.configure(state="normal")
        self.chat.delete("1.0", "end")
        self.chat.configure(state="disabled")
        self.set_start_screen(True)
        self.status.configure(text=DEFAULT_HINT)

    def stop_generation(self) -> None:
        if not self.busy or self.closed:
            return
        if self.generation_worker.cancel():
            self.stop_button.configure(state="disabled")
            self.activity.configure(text="Останавливаем генерацию…", fg="#f3c5a5")
            self.status.configure(text="Закрываем соединение с локальной моделью…")

    def close(self) -> None:
        if self.closing or self.closed:
            return
        if self.busy and not messagebox.askyesno(
            "Ответ ещё формируется",
            "Остановить генерацию и закрыть Sherlock AI?",
            parent=self.root,
        ):
            return
        unsent = self.input.get("1.0", "end-1c").strip()
        if unsent and not messagebox.askyesno(
            "Несохранённое сообщение",
            "В поле ввода остался текст, который ты не отправил. Закрыть приложение?",
            parent=self.root,
        ):
            return
        desk = self.telegram.desk
        if desk and desk.pending == "send":
            messagebox.showinfo("Telegram", "Дождись результата отправки.", parent=self.root)
            return
        if desk and not desk.confirm_close():
            return
        if self.workspace_panel is not None and not self.workspace_panel.close():
            return
        self.closing = True
        self.telegram.leave()
        self.tasks.shutdown(wait=False)
        if self.busy:
            self.stop_generation()
        if self.busy or self.tasks.active_count():
            self.activity.configure(text="Безопасно завершаем фоновые задачи…", fg="#f3c5a5")
            self.root.after(50, self._finish_close_when_idle)
        else:
            self._finalize_close()

    def _finish_close_when_idle(self) -> None:
        if self.generation_worker.is_running or self.tasks.active_count():
            self.root.after(50, self._finish_close_when_idle)
            return
        self._finalize_close()

    def _finalize_close(self) -> None:
        self.closed = True
        self.events.close()
        self.root.destroy()


def main() -> None:
    logger, log_path = configure_diagnostics()
    install_exception_hooks(logger)
    logger.info("Desktop application starting")
    try:
        root = tk.Tk()
        SherlockDesktop(root, diagnostics_log_path=log_path)
        root.mainloop()
    except Exception as exc:
        logger.error("Desktop startup or main loop failed · %s", safe_exception_summary(exc))
        raise
    finally:
        logger.info("Desktop application stopped")
        shutdown_diagnostics(logger)


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--self-test"]:
        raise SystemExit(run_self_test())
    if sys.argv[1:] == ["--gui-self-test"]:
        raise SystemExit(run_gui_self_test(SherlockDesktop))
    main()
