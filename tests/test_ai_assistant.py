import unittest

from knowledge_base import FAQ
from ai_assistant import build_messages, MODEL_NAME


class AIAssistantTests(unittest.TestCase):

    def test_all_faq_entries_are_added_to_context(self):
        messages = build_messages("Как записаться?", FAQ)
        system_text = messages[0]["content"]

        for question, answer in FAQ.items():
            self.assertIn(question, system_text)
            self.assertIn(answer, system_text)

    def test_user_question_is_preserved(self):
        question = "Как проходит консультация?"
        messages = build_messages(question, FAQ)

        self.assertEqual(messages[1]["content"], question)
        self.assertEqual(messages[1]["role"], "user")

    def test_model_name_is_local_qwen(self):
        self.assertEqual(MODEL_NAME, "qwen2.5:3b")


if __name__ == "__main__":
    unittest.main()
