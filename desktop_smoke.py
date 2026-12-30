"""Isolated packaging and GUI regression checks."""
import os
from pathlib import Path
from datetime import date
import tkinter as tk
from tkinter import ttk
from offline_workspace import OfflineWorkspace
from desktop_shell import NAV_WIDTH, COMPACT_WIDTH


def run_self_test() -> int:
    """Smoke-test bundled Tk/Tcl and isolated SQLite without network or user data."""
    from tempfile import TemporaryDirectory

    # Loading Tcl verifies that the frozen build contains its Tcl runtime.
    interpreter = tk.Tcl()
    interpreter.eval("set sherlock_smoke_test ready")
    if interpreter.eval("set sherlock_smoke_test") != "ready":
        raise RuntimeError("Tcl runtime is unavailable.")

    with TemporaryDirectory(prefix="sherlock-smoke-") as folder:
        path = Path(folder) / "workspace.sqlite3"
        with OfflineWorkspace(path) as workspace:
            task_id = workspace.add_task("Проверка сборки")
            note_id = workspace.add_note("Локальное хранилище работает")
            if workspace.list_tasks() != [(task_id, "Проверка сборки", 0)]:
                raise RuntimeError("Could not write a temporary task.")
            if not workspace.save_task_fields(
                task_id, "Проверка редактирования", "high", "2026-11-18", 25,
            ):
                raise RuntimeError("Could not update a temporary task.")
            row = workspace.list_task_estimates()[0]
            if row[1:] != ("Проверка редактирования", 0, "high", "2026-11-18", 25):
                raise RuntimeError("Could not verify updated task fields.")
        with OfflineWorkspace(path) as workspace:
            if workspace.list_notes() != [(note_id, "Локальное хранилище работает")]:
                raise RuntimeError("Could not reopen the temporary database.")
            if not workspace.delete_task(task_id):
                raise RuntimeError("Could not archive a task.")
            if workspace.list_tasks():
                raise RuntimeError("Archived task is still active.")
        with OfflineWorkspace(path) as workspace:
            if workspace.restore_last_deleted_task() != task_id:
                raise RuntimeError("Could not restore a task after reopening SQLite.")
            if workspace.list_tasks()[0][1] != "Проверка редактирования":
                raise RuntimeError("Restored task lost its title.")
            if workspace.restore_last_deleted_task() is not None:
                raise RuntimeError("Restored task was left in the archive.")
    return 0


def run_gui_self_test(desktop_class) -> int:
    """Exercise real Tk widgets with only temporary local data."""
    from tempfile import TemporaryDirectory
    from unittest.mock import patch

    with TemporaryDirectory(prefix="sherlock-gui-") as folder:
        with patch.dict(os.environ, {"LOCALAPPDATA": folder}), (
            patch(desktop_class.__module__ + ".selected_model", return_value="test-model")
        ), patch(desktop_class.__module__ + ".installed_models", return_value=["test-model"]):
            root = tk.Tk()
            root.withdraw()
            try:
                app = desktop_class(root)
                root.update_idletasks()
                # A failed model refresh must release exactly its own operation lock.
                # Startup has a separate model-check task, so preserve that baseline.
                active_before = app.operations.snapshot()["active"].get("model_check", 0)
                app.operations.begin("model_check")
                app.refresh_models_button.configure(state="disabled")
                app._handle_background_task_error("model-refresh", "simulated failure")
                active_after = app.operations.snapshot()["active"].get("model_check", 0)
                if active_after != active_before:
                    raise RuntimeError("Failed model refresh did not release its operation lock.")
                if str(app.refresh_models_button.cget("state")) != "normal":
                    raise RuntimeError("Failed model refresh left the refresh button disabled.")
                for page in ("chat", "day", "tasks", "notes", "memory", "history", "tools", "telegram", "settings"):
                    app.show_page(page)
                    root.update_idletasks()
                app.update_navigation_layout(800)
                if int(app.navigation.cget("width")) != COMPACT_WIDTH:
                    raise RuntimeError("Compact navigation did not activate.")
                app.update_navigation_layout(1200)
                if int(app.navigation.cget("width")) != NAV_WIDTH:
                    raise RuntimeError("Expanded navigation did not activate.")
                # Verify the start screen switches to history and back, without calling Ollama.
                app.show_page("chat")
                if not app.welcoming:
                    raise RuntimeError("Empty profile did not show the start screen.")
                app.input.insert("1.0", "Покажи задачи")
                app.send()
                if app.welcoming or "Задач нет" not in app.chat.get("1.0", "end"):
                    raise RuntimeError("A local command failed to open the transcript.")
                app.clear()
                if not app.welcoming:
                    raise RuntimeError("Clearing the transcript did not restore the start screen.")
                app.show_page("day")
                if app.day_empty_tasks.master != app.focus_surface.master or not app.day_empty_tasks.winfo_manager():
                    raise RuntimeError("Empty state must be separate from the focus timer.")
                app.show_page("telegram")
                stale = app.telegram.attempt
                app.show_page("notes")
                app.telegram.handle(stale, "password")
                if app.telegram.inner.winfo_children():
                    raise RuntimeError("An old login attempt reopened the password form.")
                app.show_page("telegram")
                app.telegram.handle(app.telegram.attempt, "success", 123)
                desk = app.telegram.desk
                desk.editor.insert("1.0", "Проба")
                desk.edited()
                with patch("desktop_messages.review", return_value=False), patch.object(desk, "run") as run:
                    desk.send()
                    run.assert_not_called()
                app.show_page("chat")
                app.show_page("telegram")
                if desk.book.draft(123).reply != "Проба" or desk.editor.get("1.0", "end-1c") != "Проба":
                    raise RuntimeError("The Telegram draft did not survive navigation.")
                with patch("desktop_messages.review", return_value=True), patch.object(app.tasks, "start") as start:
                    desk.send()
                    desk.send()
                    start.assert_called_once()
                    serial = start.call_args.args[-1]
                    desk.receive(serial, None, "Ошибка сети")
                    if desk.book.draft(123).reply != "Проба":
                        raise RuntimeError("The failed send lost its draft.")
                    desk.send()
                    desk.receive(serial, 100, "")
                    if desk.pending != "send":
                        raise RuntimeError("A stale callback completed another request.")
                    desk.receive(start.call_args.args[-1], 101, "")
                    if desk.editor.get("1.0", "end-1c") or desk.book.draft(123):
                        raise RuntimeError("The completed send did not clear the editor.")
                desk.exit()
                app.show_page("notes")
                if not app.workspace_panel.note_editor.winfo_manager():
                    raise RuntimeError("Note editor has no layout.")
                app.show_page("tasks")
                # Exercise actual widget callbacks, not only database methods.
                panel = app.workspace_panel
                panel.select_tab(0)
                panel.quick_task_title.insert(0, "Задача из интерфейса")
                panel.add_quick_task()
                if panel.quick_task_title.get() or len(panel.tasks.get_children()) != 1:
                    raise RuntimeError("Quick task creation failed in Tk.")
                task_id = int(panel.tasks.get_children()[0])
                other_id = panel.store.add_task("Вторая проверочная задача")
                panel.refresh()
                panel.task_search.set("ИНТЕРФЕЙСА")
                if tuple(panel.tasks.get_children()) != (str(task_id),):
                    raise RuntimeError("Task search did not filter case-insensitively.")
                panel.task_filter.set("Выполненные")
                panel.refresh()
                if panel.tasks.get_children():
                    raise RuntimeError("Task search ignored the status filter.")
                panel.task_filter.set("Все")
                panel.task_search.set("Несуществующий текст")
                if panel.tasks.get_children() or "По запросу" not in panel.tasks_hint.cget("text"):
                    raise RuntimeError("Task search empty state did not appear.")
                panel.task_search.set("")
                if len(panel.tasks.get_children()) != 2:
                    raise RuntimeError("Clearing task search did not restore all tasks.")
                panel.task_filter.set("Открытые")
                panel.refresh()
                # Edit a task through its actual modal form and Save button.
                panel.open_task_editor(task_id)
                editor = next(
                    child for child in root.winfo_children()
                    if isinstance(child, tk.Toplevel)
                )
                def descendants(widget):
                    for child in widget.winfo_children():
                        yield child
                        yield from descendants(child)
                fields = [child for child in descendants(editor) if type(child) is tk.Entry]
                if len(fields) != 4:
                    raise RuntimeError("Task editor fields are missing.")
                fields[0].delete(0, "end")
                fields[0].insert(0, "Задача после правки")
                fields[1].insert(0, "Sherlock AI")
                fields[2].insert(0, "35")
                fields[3].insert(0, date.today().isoformat())
                priority_picker = next(
                    child for child in descendants(editor) if isinstance(child, ttk.Combobox)
                )
                priority_picker.set("Высокий")
                save_button = next(
                    child for child in descendants(editor)
                    if isinstance(child, tk.Button) and child.cget("text") == "Сохранить"
                )
                save_button.invoke()
                updated = next(row for row in panel.store.list_task_estimates() if row[0] == task_id)
                if updated[1:] != ("Задача после правки", 0, "high", date.today().isoformat(), 35):
                    raise RuntimeError("Task modal did not save all fields.")
                if panel.store.list_task_projects().get(task_id) != "Sherlock AI":
                    raise RuntimeError("Task project was not saved.")
                panel.project_filter.set("Sherlock AI")
                panel.refresh()
                if tuple(panel.tasks.get_children()) != (str(task_id),):
                    raise RuntimeError("Project filter did not select its tasks.")
                overview_rows = panel.store.list_project_overview(date.today().isoformat())
                project_row = next(row for row in overview_rows if row[0] == "Sherlock AI")
                if project_row[1:7] != (1, 1, 0, 0, 1, 35) or project_row[7] != 0:
                    raise RuntimeError("Project dashboard aggregates are incorrect.")
                unassigned_row = next(row for row in overview_rows if row[0] == "")
                if unassigned_row[1:4] != (1, 1, 0):
                    raise RuntimeError("Unassigned tasks are missing from project overview.")
                panel.open_project_overview()
                overview_table = panel.project_overview_table
                project_item = next(
                    item for item in overview_table.get_children()
                    if overview_table.item(item, "values")[0] == "Sherlock AI"
                )
                overview_table.selection_set(project_item)
                overview_buttons = [
                    child for child in descendants(panel.project_overview_window)
                    if isinstance(child, tk.Button)
                    and child.cget("text") == "Открыть задачи проекта"
                ]
                overview_buttons[0].invoke()
                if panel.project_filter.get() != "Sherlock AI" or (
                    tuple(panel.tasks.get_children()) != (str(task_id),)
                ):
                    raise RuntimeError("Project dashboard navigation failed.")
                # A standalone project must exist before any task is assigned.
                panel.open_project_overview()
                controls = [
                    child for child in descendants(panel.project_overview_window)
                    if isinstance(child, tk.Button) and child.cget("text") == "+ Проект"
                ]
                controls[0].invoke()
                project_editor = panel.project_editor_window
                title_input = next(
                    child for child in descendants(project_editor) if type(child) is tk.Entry
                )
                title_input.insert(0, "Новый проект")
                text_inputs = [child for child in descendants(project_editor) if type(child) is tk.Text]
                text_inputs[0].insert("1.0", "Описание проекта")
                text_inputs[1].insert("1.0", "Цель проекта")
                project_priority = next(
                    child for child in descendants(project_editor)
                    if isinstance(child, ttk.Combobox)
                )
                project_priority.set("Высокий")
                project_save = next(
                    child for child in descendants(project_editor)
                    if isinstance(child, tk.Button) and child.cget("text") == "Сохранить проект"
                )
                project_save.invoke()
                if ("Новый проект", "Описание проекта", "Цель проекта", "high") not in (
                    panel.store.list_project_details()
                ):
                    raise RuntimeError("Standalone project metadata was not saved.")
                independent = next(
                    row for row in panel.store.list_project_overview() if row[0] == "Новый проект"
                )
                if independent[1:] != (0, 0, 0, 0, 0, 0, 0):
                    raise RuntimeError("Empty project has fictitious tasks.")
                if "Новый проект" not in panel.project_filter_picker.cget("values"):
                    raise RuntimeError("Standalone project is missing from task filters.")
                dashboard_row = next(
                    panel.project_overview_table.item(item, "values")
                    for item in panel.project_overview_table.get_children()
                    if panel.project_overview_table.item(item, "values")[0] == "Новый проект"
                )
                if dashboard_row[1:3] != ("Высокий", "▱" * 10 + " 0%"):
                    raise RuntimeError("Dashboard priority or empty progress was not rendered.")
                panel.project_overview_window.destroy()
                panel.project_filter.set("Без проекта")
                panel.refresh()
                if panel.tasks.exists(str(task_id)):
                    raise RuntimeError("Unassigned project filter showed an assigned task.")
                panel.project_filter.set("Все проекты")
                panel.refresh()
                values = panel.tasks.item(str(task_id), "values")
                if "[Sherlock AI] Задача после правки" not in values:
                    raise RuntimeError("Task list did not show its project.")
                if "● Высокий" not in values or "Сегодня" not in values:
                    raise RuntimeError("Task priority or due date styling was not shown.")
                panel.task_filter.set("Открытые")
                panel.refresh()
                panel.tasks.selection_set(str(task_id))
                panel.toggle_task_shortcut()
                finished = next(row for row in panel.store.list_tasks() if row[0] == task_id)
                if finished[2] != 1 or panel.tasks.exists(str(task_id)):
                    raise RuntimeError("Quick completion did not update or hide the task.")
                if panel.status.cget("text") != "Задача отмечена выполненной.":
                    raise RuntimeError("Quick completion feedback was not displayed.")
                panel.task_filter.set("Выполненные")
                panel.refresh()
                panel.tasks.selection_set(str(task_id))
                panel.toggle_task_shortcut()
                reopened = next(row for row in panel.store.list_tasks() if row[0] == task_id)
                if reopened[2] != 0 or panel.tasks.exists(str(task_id)):
                    raise RuntimeError("Quick restore did not reopen the completed task.")
                if panel.status.cget("text") != "Задача возвращена в работу.":
                    raise RuntimeError("Quick restore feedback was not displayed.")
                panel.task_filter.set("Открытые")
                panel.refresh()
                if not panel.tasks.exists(str(task_id)):
                    raise RuntimeError("Restored task is missing from open tasks.")
                panel.tasks.selection_set(str(task_id))
                with patch("offline_workspace_app.messagebox.askyesno", return_value=True):
                    panel.delete_task()
                if panel.tasks.exists(str(task_id)):
                    raise RuntimeError("Deleted task still appears in active list.")
                panel.undo_delete_task()
                if not panel.tasks.exists(str(task_id)):
                    raise RuntimeError("Undo did not restore the deleted task.")
                if panel.store.list_task_projects().get(task_id) != "Sherlock AI":
                    raise RuntimeError("Restoring a deleted task lost its project.")
                if panel.status.cget("text") != "Удалённая задача восстановлена.":
                    raise RuntimeError("Delete undo feedback was not displayed.")
                panel.task_filter.set("Открытые")
                panel.refresh()
                # The archive must restore an arbitrary filtered item, not just the last.
                third_id = panel.store.add_task("Третья архивная задача")
                panel.store.delete_task(other_id)
                panel.store.delete_task(third_id)
                panel.open_task_archive()
                panel.archive_query.set("ВТОРАЯ")
                archive_ids = panel.archive_table.get_children()
                if len(archive_ids) != 1:
                    raise RuntimeError("Archive search did not filter deleted tasks.")
                panel.archive_table.selection_set(archive_ids[0])
                archive_window = panel.archive_window
                restore_button = next(
                    child for child in descendants(archive_window)
                    if isinstance(child, tk.Button) and child.cget("text") == "Восстановить выбранную"
                )
                restore_button.invoke()
                if not any(task[1] == "Вторая проверочная задача" for task in panel.store.list_tasks()):
                    raise RuntimeError("Selected archived task was not restored.")
                if len(panel.store.list_deleted_tasks()) != 1:
                    raise RuntimeError("Restoring a selected task removed other archived tasks.")
                archive_window.destroy()
                panel.select_tab(1)
                panel.note_editor.insert("1.0", "Заметка из интерфейса")
                panel.save_note()
                if panel.status.cget("text") != "Новая заметка сохранена.":
                    raise RuntimeError("Note save feedback was not displayed.")
                notes = panel.store.list_notes()
                if len(notes) != 1 or notes[0][1] != "Заметка из интерфейса":
                    raise RuntimeError("Note editor failed to save.")
                panel.notes.selection_set(str(notes[0][0]))
                panel.edit_note()
                if panel.note_counter.cget("text") != f"{len(notes[0][1])} / 1000":
                    raise RuntimeError("Note counter did not refresh on edit.")
                panel.note_editor.insert("end", " — обновлена")
                panel.save_note()
                if panel.status.cget("text") != "Заметка обновлена и сохранена.":
                    raise RuntimeError("Note update feedback was not displayed.")
                if panel.store.list_notes()[0][1] != "Заметка из интерфейса — обновлена":
                    raise RuntimeError("Note editor failed to update.")
                panel.select_tab(2)
                panel.memory_editor.insert("1.0", "Факт из интерфейса")
                panel.save_memory()
                if panel.status.cget("text") != "Новый факт памяти сохранён.":
                    raise RuntimeError("Memory save feedback was not displayed.")
                memories = panel.store.list_memories()
                if len(memories) != 1 or memories[0][1] != "Факт из интерфейса":
                    raise RuntimeError("Memory editor failed to save.")
                panel.memories.selection_set(str(memories[0][0]))
                panel.edit_memory()
                if panel.memory_counter.cget("text") != f"{len(memories[0][1])} / 500":
                    raise RuntimeError("Memory counter did not refresh on edit.")
                panel.memory_editor.insert("end", " — обновлён")
                panel.save_memory()
                if panel.status.cget("text") != "Факт памяти обновлён и сохранён.":
                    raise RuntimeError("Memory update feedback was not displayed.")
                if panel.store.list_memories()[0][1] != "Факт из интерфейса — обновлён":
                    raise RuntimeError("Memory editor failed to update.")
                # Drafts must survive switching to another page.
                panel.note_editor.insert("1.0", "Черновик")
                app.show_page("chat")
                app.show_page("notes")
                if panel.note_editor.get("1.0", "end-1c") != "Черновик":
                    raise RuntimeError("Unsaved note draft was lost on navigation.")
                panel.note_editor.delete("1.0", "end")
                app.show_page("chat")
                app.close()
                # Verify persistence across SQLite connections after the UI closes.
                with OfflineWorkspace(Path(folder) / "SherlockAI" / "workspace.sqlite3") as saved:
                    if not any(row[0] == task_id for row in saved.list_tasks()):
                        raise RuntimeError("Task was lost after closing Tk.")
                    if saved.list_notes()[0][1] != "Заметка из интерфейса — обновлена":
                        raise RuntimeError("Note was lost after closing Tk.")
                    if saved.list_memories()[0][1] != "Факт из интерфейса — обновлён":
                        raise RuntimeError("Memory was lost after closing Tk.")
            finally:
                # A failed assertion must not leave SQLite locked on Windows.
                panel = getattr(locals().get("app"), "workspace_panel", None)
                if panel is not None:
                    panel.store.close()
                try:
                    root.destroy()
                except tk.TclError:
                    # app.close() has already destroyed the Tcl application.
                    pass
    return 0
