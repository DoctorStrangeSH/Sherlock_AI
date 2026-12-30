"""Local model and user preferences."""
import tkinter as tk
from tkinter import ttk
from desktop_settings import save_desktop_settings
from desktop_diagnostics import safe_exception_summary
from desktop_theme import BACKGROUND, SURFACE, INPUT, TEXT, MUTED, ACCENT, TONES, heading, panel, scroller


class PreferencesPage:
    def build_preferences(self):
        self.settings_page = tk.Frame(self.content_area, bg=BACKGROUND)
        self.settings_canvas, settings_content = scroller(self.settings_page)
        heading(settings_content, "Настройки", "Модель, ответы, напоминания и локальные данные")

        def settings_card(title, subtitle):
            surface, card = panel(settings_content)
            surface.pack(fill="x", padx=28, pady=(0, 14))
            tk.Label(card, text=title, bg=SURFACE, fg=TEXT,
                     font=("Segoe UI", 12, "bold")).pack(anchor="w")
            tk.Label(card, text=subtitle, bg=SURFACE, fg=MUTED,
                     font=("Segoe UI", 9), justify="left", wraplength=590).pack(
                         anchor="w", pady=(3, 12))
            return card

        model_card = settings_card(
            "Локальная модель",
            "Запусти Ollama и обнови список установленных моделей.")
        self.model_label = tk.Label(model_card, text="Модель: проверяется…",
                                    bg=SURFACE, fg="#a9f6ce", font=("Segoe UI", 10))
        self.model_label.pack(anchor="w", pady=(0, 8))
        model_controls = tk.Frame(model_card, bg=SURFACE)
        model_controls.pack(fill="x")
        self.model_picker = ttk.Combobox(
            model_controls, textvariable=self.model_choice, width=26,
            state="readonly", style="Sherlock.TCombobox")
        self.model_picker.pack(side="left")
        self.model_picker.bind("<<ComboboxSelected>>", self.save_model_choice)
        self.refresh_models_button = tk.Button(
            model_controls, text="Обновить список",
            command=self.refresh_model_list, bg=INPUT, fg=TEXT,
            activebackground=ACCENT, activeforeground=BACKGROUND,
            relief="flat", padx=11, pady=6,
        )
        self.refresh_models_button.pack(side="left", padx=(9, 0))

        behavior_card = settings_card(
            "Стиль ответа",
            "Выбери, насколько подробными будут ответы, и как Шерлок будет общаться.")
        self.tone = tk.StringVar(value=self.load_tone())
        behavior_fields = tk.Frame(behavior_card, bg=SURFACE)
        behavior_fields.pack(fill="x")
        performance_column = tk.Frame(behavior_fields, bg=SURFACE)
        performance_column.pack(side="left", padx=(0, 20))
        tk.Label(performance_column, text="Режим ответа", bg=SURFACE, fg=MUTED).pack(anchor="w")
        self.performance_picker = ttk.Combobox(
            performance_column, textvariable=self.performance,
            values=["Быстро", "Баланс", "Качество"], width=16,
            state="readonly", style="Sherlock.TCombobox")
        self.performance_picker.pack(anchor="w", pady=(6, 0))
        self.performance_picker.bind("<<ComboboxSelected>>", self.save_model_choice)
        tone_column = tk.Frame(behavior_fields, bg=SURFACE)
        tone_column.pack(side="left")
        tk.Label(tone_column, text="Характер общения", bg=SURFACE, fg=MUTED).pack(anchor="w")
        picker = ttk.Combobox(
            tone_column, textvariable=self.tone, state="readonly",
            values=list(TONES), width=17, style="Sherlock.TCombobox")
        picker.pack(anchor="w", pady=(6, 0))
        picker.bind("<<ComboboxSelected>>", self.save_model_choice)
        tk.Label(behavior_card,
                 text="Быстро — коротко · Баланс — на каждый день · Качество — больше контекста",
                 bg=SURFACE, fg=MUTED, justify="left", wraplength=590,
                 font=("Segoe UI", 9)).pack(anchor="w", pady=(12, 0))

        reminder_card = settings_card(
            "Напоминания",
            "Шерлок напомнит о сроках задач, пока приложение открыто.")
        tk.Checkbutton(reminder_card, text="Включить напоминания о задачах",
                       variable=self.reminders_enabled, command=self.save_model_choice,
                       bg=SURFACE, fg=TEXT, selectcolor=INPUT,
                       activebackground=SURFACE, activeforeground=TEXT,
                       font=("Segoe UI", 10)).pack(anchor="w")
        reminder_time_row = tk.Frame(reminder_card, bg=SURFACE)
        reminder_time_row.pack(anchor="w", pady=(10, 0))
        tk.Label(reminder_time_row, text="Показывать после", bg=SURFACE, fg=MUTED).pack(
            side="left", padx=(0, 10))
        self.reminder_time_picker = ttk.Combobox(
            reminder_time_row, textvariable=self.reminder_time, width=10,
            values=["08:00", "09:00", "10:00", "12:00", "15:00", "18:00", "20:00"],
            state="readonly", style="Sherlock.TCombobox")
        self.reminder_time_picker.pack(side="left")
        self.reminder_time_picker.bind("<<ComboboxSelected>>", self.save_model_choice)
        tk.Label(reminder_card,
                 text="Проверка раз в минуту. Без фоновой службы и системных уведомлений.",
                 bg=SURFACE, fg=MUTED, wraplength=590, justify="left",
                 font=("Segoe UI", 9)).pack(anchor="w", pady=(11, 0))

        privacy_card = settings_card(
            "Приватность",
            "Задачи, заметки, память и сохранённые диалоги находятся в локальной базе SQLite.")
        tk.Label(privacy_card,
                 text="Ничего не отправляется в облако автоматически. "
                      "Анализ файлов запускается только по твоему выбору.",
                 bg=SURFACE, fg="#a9f6ce", justify="left", wraplength=590,
                 font=("Segoe UI", 9)).pack(anchor="w")
        tk.Button(
            privacy_card, text="Сохранить диагностический отчёт",
            command=self.export_diagnostics, bg=INPUT, fg=TEXT,
            activebackground=ACCENT, activeforeground=BACKGROUND,
            relief="flat", padx=12, pady=8,
        ).pack(anchor="w", pady=(12, 0))
        tk.Label(
            privacy_card,
            text="Отчёт содержит технические сведения и очищенные журналы. "
                 "Переписки, запросы и ответы модели в него не входят.",
            bg=SURFACE, fg=MUTED, justify="left", wraplength=590,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(8, 0))

    def load_model_choice(self) -> str:
        return self.settings["model"]

    def load_tone(self) -> str:
        return self.settings["tone"]

    def load_reminder_time(self) -> str:
        return self.settings["reminder_time"]

    def load_reminders_enabled(self) -> bool:
        return self.settings["reminders_enabled"]

    def load_performance(self) -> str:
        return self.settings["performance"]

    def save_model_choice(self, event=None) -> None:
        self.update_model_caption()
        self.settings = {
            "model": self.model_choice.get(),
            "performance": self.performance.get(),
            "tone": self.tone.get(),
            "reminders_enabled": self.reminders_enabled.get(),
            "reminder_time": self.reminder_time.get(),
        }
        try:
            save_desktop_settings(self.model_config_path, self.settings)
        except OSError as exc:
            self.logger.error("Could not save desktop settings · %s", safe_exception_summary(exc))
            self.status.configure(text="Не удалось сохранить настройки приложения.")

    def update_model_caption(self):
        if not getattr(self, "auto_model", ""):
            return
        selected = self.model_choice.get()
        active = self.auto_model if selected == "Авто" else selected
        self.chat_model_status.configure(text="●  " + active[:38], fg="#98e7c9")
        self.model_label.configure(text="Модель: " + active, fg="#98e7c9")
