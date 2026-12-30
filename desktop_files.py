"""Local file preview and consent-based analysis."""
import tkinter as tk
from tkinter import messagebox, filedialog
from desktop_theme import text_view
from local_file_preview import preview_text_file
from local_document_analysis import build_document_prompt, MAX_ANALYSIS_CHARS
from local_folder_search import search_text_folder
from local_recent_files import recent_text_files, format_recent_file
from local_action_policy import may_execute
from desktop_theme import BACKGROUND, SURFACE, INPUT, TEXT, MUTED, ACCENT, heading, Action


class FilesPage:
    def build_files(self):
        self.tools_page = tk.Frame(self.content_area, bg=BACKGROUND)
        heading(self.tools_page, "Файлы", "Для анализа Шерлок попросит разрешение передать текст локальной модели.")
        actions = tk.Frame(self.tools_page, bg=BACKGROUND)
        actions.pack(fill="x", padx=28)
        Action(actions, "Открыть файл", "tools", self.open_local_file,
               width=160, primary=True).pack(side="left")
        self.analyze_file_button = tk.Button(actions, text="Анализ с ИИ", command=self.analyze_local_file,
                                             bg=INPUT, fg=TEXT, relief="flat", padx=16, pady=9, state="disabled")
        self.analyze_file_button.pack(side="left", padx=10, pady=6)
        self.file_details = tk.Label(self.tools_page, text="Предпросмотр", bg=BACKGROUND, fg=MUTED,
                                     wraplength=520, justify="left")
        self.file_details.pack(anchor="w", padx=28, pady=(12, 6))
        preview_area, self.file_preview = text_view(self.tools_page, wrap="word", bg=SURFACE, fg=TEXT,
                                         font=("Consolas", 10), state="disabled", relief="flat",
                                         padx=12, pady=10)
        self.file_preview.configure(height=3, fg=TEXT)
        self.preview_hint = tk.Label(self.file_preview, text="Здесь появится текст выбранного файла",
                                     bg=SURFACE, fg=MUTED, font=("Segoe UI", -14))
        self.preview_hint.place(relx=.5, rely=.5, anchor="center")
        search_bar = tk.Frame(self.tools_page, bg=BACKGROUND)
        search_bar.pack(fill="x", padx=28, pady=(0, 7))
        tk.Button(search_bar, text="Папка…", command=self.choose_search_folder,
                  bg=INPUT, fg=TEXT, relief="flat", padx=10, pady=6).pack(side="left")
        self.search_query = tk.Entry(search_bar, bg=INPUT, fg=TEXT, insertbackground=TEXT,
                                     relief="flat", font=("Segoe UI", 10))
        self.search_query.pack(side="left", fill="x", expand=True, padx=8, ipady=6)
        self.search_query.bind("<Return>", lambda _: self.start_folder_search())
        self.search_button = tk.Button(search_bar, text="Найти", command=self.start_folder_search,
                                       bg=ACCENT, fg=BACKGROUND, relief="flat", padx=10, pady=6)
        self.search_button.pack(side="left")
        self.recent_button = tk.Button(search_bar, text="Недавние", command=self.start_recent_files,
                                       bg=INPUT, fg=TEXT, relief="flat", padx=10, pady=6)
        self.recent_button.pack(side="left", padx=(8, 0))
        self.search_details = tk.Label(self.tools_page, text="Выбери папку для поиска по содержимому или просмотра недавних файлов.",
                                        bg=BACKGROUND, fg=MUTED, wraplength=520, justify="left")
        self.search_details.pack(anchor="w", padx=28)
        results_area, self.search_results = text_view(self.tools_page, height=4, wrap="word", bg=SURFACE,
                                            fg=TEXT, font=("Consolas", 9), state="disabled",
                                            relief="flat", padx=12, pady=7)
        results_area.pack(fill="x", padx=28, pady=(4, 12))
        preview_area.pack(fill="both", expand=True, padx=28, pady=(0, 9), before=search_bar)

    def open_local_file(self) -> None:
        path = filedialog.askopenfilename(parent=self.root, title="Выбрать текстовый файл",
                                         filetypes=[("Текстовые файлы", "*.txt *.md *.json *.csv *.tsv *.log *.py *.yaml *.yml *.ini *.toml"),
                                                    ("Все файлы", "*.*")])
        if not path:
            return
        try:
            preview = preview_text_file(path)
            details = "{} · {} байт".format(preview["name"], preview["size"])
            if preview["truncated"]:
                details += " · показано только начало файла"
            content = preview["content"]
            self.selected_file_name = preview["name"]
            self.selected_file_excerpt = content
            self.analyze_file_button.configure(state="normal" if content.strip() else "disabled")
        except (OSError, ValueError) as exc:
            self.selected_file_name = ""
            self.selected_file_excerpt = ""
            self.analyze_file_button.configure(state="disabled")
            details = "Не удалось открыть файл: " + str(exc)
            content = ""
        self.preview_hint.place_forget()
        self.file_details.configure(text=details)
        self.file_preview.configure(state="normal")
        self.file_preview.delete("1.0", "end")
        self.file_preview.insert("1.0", content)
        self.file_preview.configure(state="disabled")

    def analyze_local_file(self) -> None:
        if self.busy or self.closed:
            messagebox.showinfo("Sherlock AI занят", "Дождись завершения текущего ответа.", parent=self.root)
            return
        if not self.selected_file_excerpt.strip():
            return
        if self.input.get("1.0", "end-1c").strip():
            messagebox.showinfo("Несохранённый черновик",
                                "В чате уже есть черновик. Отправь или удали его перед анализом файла.",
                                parent=self.root)
            return
        prompt, sent_chars = build_document_prompt(self.selected_file_name, self.selected_file_excerpt)
        confirmed = messagebox.askyesno(
            "Передать фрагмент локальной модели?",
            "Файл: {}\n\nВ локальную Ollama будет передано до {} символов из выбранного файла "
            "(сейчас: {}).\n\nТекст будет виден в чате и войдёт в историю текущего диалога. "
            "Он не сохраняется на диск автоматически. Продолжить?".format(
                self.selected_file_name, MAX_ANALYSIS_CHARS, sent_chars),
            parent=self.root,
        )
        if not may_execute("analyze_file", confirmed=confirmed):
            return
        self.show_page("chat")
        self.input.insert("1.0", prompt)
        self.send()

    def choose_search_folder(self) -> None:
        folder = filedialog.askdirectory(parent=self.root, title="Выбрать папку для локального поиска")
        if folder:
            self.search_folder = folder
            self.search_details.configure(text="Папка: " + folder)

    def start_folder_search(self, command_question=None, command_query=None) -> None:
        if self.searching or self.closed:
            return
        if not self.search_folder:
            self.search_details.configure(text="Сначала выбери папку.")
            return
        query = command_query if command_query is not None else self.search_query.get().strip()
        if not query or len(query) > 120:
            self.search_details.configure(text="Введите запрос длиной от 1 до 120 символов.")
            return
        self.searching = True
        self.operations.begin("file_search")
        self.search_button.configure(state="disabled")
        self.recent_button.configure(state="disabled")
        self.search_details.configure(text="Ищу в выбранной папке…")
        try:
            self.tasks.start("folder-search", self.search_folder_worker,
                             self.search_folder, query, command_question,
                             on_error=self._on_background_task_error)
        except RuntimeError:
            self.operations.finish("file_search")
            self.searching = False
            self.search_button.configure(state="normal")
            self.recent_button.configure(state="normal")
            self.search_details.configure(text="Не удалось запустить поиск. Попробуй ещё раз.")

    def start_recent_files(self, command_question=None) -> None:
        if self.searching or self.closed:
            return
        if not self.search_folder:
            self.search_details.configure(text="Сначала выбери папку.")
            return
        self.searching = True
        self.operations.begin("file_search")
        self.search_button.configure(state="disabled")
        self.recent_button.configure(state="disabled")
        self.search_details.configure(text="Проверяю даты изменения файлов…")
        try:
            self.tasks.start("recent-files", self.recent_files_worker,
                             self.search_folder, command_question,
                             on_error=self._on_background_task_error)
        except RuntimeError:
            self.operations.finish("file_search")
            self.searching = False
            self.search_button.configure(state="normal")
            self.recent_button.configure(state="normal")
            self.search_details.configure(text="Не удалось запустить проверку файлов. Попробуй ещё раз.")

    def recent_files_worker(self, folder: str, question=None, cancel_event=None) -> None:
        try:
            result = recent_text_files(folder, cancel_event=cancel_event)
            if cancel_event is not None and cancel_event.is_set():
                return
            self.events.put(("recent_files", result, None, question))
        except Exception as exc:
            if cancel_event is not None and cancel_event.is_set():
                return
            self.events.put(("recent_files", None, str(exc) or "Неизвестная ошибка.", question))

    def display_recent_files(self, result, error, question=None) -> None:
        self.operations.finish("file_search")
        self.searching = False
        self.search_button.configure(state="normal")
        self.recent_button.configure(state="normal")
        if error:
            self.search_details.configure(text="Ошибка просмотра: " + error)
            if question:
                self.append("Sherlock AI", "Не удалось показать файлы: " + error, "assistant")
            return
        self.search_details.configure(text="Недавно изменённые документы · проверено: {}{}".format(
            result["checked"], " · достигнут лимит" if result["limit_reached"] else ""))
        entries = [format_recent_file(item) for item in result["files"]]
        self.search_results.configure(state="normal")
        self.search_results.delete("1.0", "end")
        self.search_results.insert("1.0", "\n\n".join(entries) if entries else "Текстовых файлов не найдено.")
        self.search_results.configure(state="disabled")
        if question:
            self.append("Sherlock AI", "Последние документы (подробности в «Инструментах»):\n" +
                        ("\n".join(item["path"] for item in result["files"][:5]) or "Файлов нет."), "assistant")

    def search_folder_worker(self, folder: str, query: str, question=None, cancel_event=None) -> None:
        try:
            result = search_text_folder(folder, query, cancel_event=cancel_event)
            if cancel_event is not None and cancel_event.is_set():
                return
            self.events.put(("folder_search", result, None, question))
        except Exception as exc:
            if cancel_event is not None and cancel_event.is_set():
                return
            self.events.put(("folder_search", None, str(exc) or "Неизвестная ошибка.", question))

    def display_folder_search(self, result, error, question=None) -> None:
        self.operations.finish("file_search")
        self.searching = False
        self.search_button.configure(state="normal")
        self.recent_button.configure(state="normal")
        if error:
            self.search_details.configure(text="Ошибка поиска: " + error)
            if question:
                self.append("Sherlock AI", "Поиск не завершён: " + error, "assistant")
            return
        self.search_details.configure(text="Проверено: {} · найдено: {} · пропущено: {}{}".format(
            result["checked"], len(result["matches"]), result["skipped"],
            " · достигнут лимит поиска" if result["limit_reached"] else ""))
        lines = []
        for item in result["matches"]:
            lines.append("{}\n  {}\n".format(item["path"], item["excerpt"]))
        self.search_results.configure(state="normal")
        self.search_results.delete("1.0", "end")
        self.search_results.insert("1.0", "\n".join(lines) if lines else "Совпадений не найдено.")
        self.search_results.configure(state="disabled")
        if question:
            self.append("Sherlock AI", "Найдено совпадений: {}. Подробности в «Инструментах».\n{}".format(
                len(result["matches"]), "\n".join(item["path"] for item in result["matches"][:5])), "assistant")
