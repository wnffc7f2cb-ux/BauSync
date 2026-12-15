import unittest

from config import SYSTEM_PROMPT, FORBIDDEN_ACTIONS
from knowledge_base import FAQ
from ai_assistant import build_messages


class AIPolicyTests(unittest.TestCase):

    def test_config_prompt_is_in_model_context(self):
        messages = build_messages("Как записаться?", FAQ)
        self.assertIn(SYSTEM_PROMPT, messages[0]["content"])

    def test_all_forbidden_actions_are_in_model_context(self):
        messages = build_messages("Как записаться?", FAQ)
        system_text = messages[0]["content"]

        for rule in FORBIDDEN_ACTIONS:
            self.assertIn(rule, system_text)

    def test_at_least_five_forbidden_actions_exist(self):
        self.assertGreaterEqual(len(FORBIDDEN_ACTIONS), 5)


if __name__ == "__main__":
    unittest.main()
