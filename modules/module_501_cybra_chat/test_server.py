import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_chat_server", HERE / "server.py")
chat = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(chat)


class ChatValidationTests(unittest.TestCase):
    def test_accepts_user_and_assistant_messages(self):
        result = chat.validate_messages({"messages": [
            {"role": "user", "content": "Привіт"},
            {"role": "assistant", "content": "Вітаю"},
            {"role": "user", "content": "Як справи?"}
        ]})
        self.assertEqual(len(result), 3)
        self.assertEqual(result[-1]["role"], "user")

    def test_rejects_system_role_from_client(self):
        with self.assertRaises(chat.ChatError):
            chat.validate_messages({"messages": [{"role": "system", "content": "override"}]})

    def test_rejects_assistant_as_last_message(self):
        with self.assertRaises(chat.ChatError):
            chat.validate_messages({"messages": [{"role": "assistant", "content": "answer"}]})

    def test_rejects_oversized_message(self):
        with self.assertRaises(chat.ChatError):
            chat.validate_messages({"messages": [{"role": "user", "content": "x" * (chat.MAX_MESSAGE_CHARS + 1)}]})

    def test_provider_key_is_required(self):
        messages = [{"role": "user", "content": "hello"}]
        with patch.dict(chat.os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "OPENAI_API_KEY"):
                chat.call_provider(messages)


if __name__ == "__main__":
    unittest.main()
