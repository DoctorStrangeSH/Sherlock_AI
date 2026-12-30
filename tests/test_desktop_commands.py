"""Chat routing exercises the real parser and an isolated SQLite workspace."""
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from desktop_commands import ChatCommands
from offline_workspace import OfflineWorkspace


class DesktopCommandsTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(patch.dict(os.environ, {"LOCALAPPDATA": folder.name}))
        self.confirm = self.enterContext(patch("desktop_commands.messagebox.askyesno", return_value=False))
        self.chat = ChatCommands()
        self.chat.root = self.chat.workspace_panel = None
        self.chat.busy = self.chat.closed = False
        self.chat.input = Mock()
        self.chat.append = Mock()
        self.chat._generate = Mock()
        self.chat.model_choice = Mock()
        self.chat.model_choice.get.return_value = "Авто"

    def send(self, question):
        self.chat.input.get.return_value = question
        self.chat.send()

    def test_declined_write_never_reaches_model_or_database(self):
        for question in ("Добавь задачу: встреча", "Создай заметку: план", "Запомни, что я люблю кофе"):
            self.send(question)
        self.chat._generate.assert_not_called()
        self.assertEqual(self.confirm.call_count, 3)
        with OfflineWorkspace() as workspace:
            self.assertEqual(workspace.list_tasks(), [])
            self.assertEqual(workspace.list_notes(), [])
            self.assertEqual(workspace.list_memories(), [])

    def test_approved_task_can_be_found_and_completed(self):
        self.confirm.return_value = True
        self.send("Добавь задачу: встреча")
        self.send("Покажи задачи")
        self.assertIn("встреча", self.chat.append.call_args.args[1])
        self.send("Заверши задачу #1")
        with OfflineWorkspace() as workspace:
            self.assertEqual(workspace.list_tasks(), [(1, "встреча", 1)])
        self.chat._generate.assert_not_called()

    def test_memory_is_local_even_when_preferred_model_is_offline(self):
        self.confirm.return_value = True
        self.chat.model_choice.get.return_value = "offline"
        self.send("Запомни, что я люблю кофе")
        with OfflineWorkspace() as workspace:
            self.assertEqual(workspace.list_memories(), [(1, "я люблю кофе")])
        self.chat._generate.assert_not_called()

    def test_chat_goes_to_model_once_and_ignores_busy_input(self):
        self.send("Привет")
        self.chat.busy = True
        self.send("Создай заметку: план")
        self.chat._generate.assert_called_once_with("Привет", "Авто")
        self.confirm.assert_not_called()
        self.chat.input.delete.assert_called_once()
