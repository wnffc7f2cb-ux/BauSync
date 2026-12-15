import unittest

from knowledge_base import classify


class ClassificationTests(unittest.TestCase):

    def test_complaint(self):
        self.assertEqual(
            classify("У меня проблема с работой бота"),
            "жалоба"
        )

    def test_question(self):
        self.assertEqual(
            classify("Как записаться на консультацию?"),
            "вопрос по базе знаний"
        )

    def test_request(self):
        self.assertEqual(
            classify("Хочу записаться"),
            "заявка"
        )

    def test_out_of_scope(self):
        self.assertEqual(
            classify("Привет"),
            "непонятно/вне темы"
        )


if __name__ == "__main__":
    unittest.main()
