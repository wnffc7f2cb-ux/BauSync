import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from logger import INITIAL_HASH, calculate_hash


class LogIntegrityTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.log_path = Path(self.temp_dir.name) / "events.jsonl"

    def tearDown(self):
        self.temp_dir.cleanup()

    def make_event(self, category, result, previous_hash):
        event = {
            "time": "2026-12-15T12:00:00",
            "category": category,
            "result": result,
            "prev_hash": previous_hash
        }
        event["hash"] = calculate_hash(event)
        return event

    def write_events(self, events):
        with self.log_path.open("w", encoding="utf-8") as file:
            for event in events:
                file.write(json.dumps(event, ensure_ascii=False) + "\n")

    def run_verification(self):
        import verify_log

        output = StringIO()

        with patch("verify_log.LOG_FILE", str(self.log_path)):
            with redirect_stdout(output):
                result = verify_log.verify()

        return result, output.getvalue()

    def test_valid_two_event_chain(self):
        first = self.make_event("Заявка", "Создана", INITIAL_HASH)
        second = self.make_event("AI fallback", "Передан администратору", first["hash"])

        self.write_events([first, second])

        result, output = self.run_verification()

        self.assertTrue(result)
        self.assertIn("Событий: 2", output)

    def test_modified_event_is_detected(self):
        event = self.make_event("Заявка", "Создана", INITIAL_HASH)
        event["result"] = "Изменённый результат"

        self.write_events([event])

        result, output = self.run_verification()

        self.assertFalse(result)
        self.assertIn("Неверный хэш", output)

    def test_broken_chain_link_is_detected(self):
        event = self.make_event("Заявка", "Создана", "incorrect_previous_hash")

        self.write_events([event])

        result, output = self.run_verification()

        self.assertFalse(result)
        self.assertIn("Ошибка цепочки", output)

    def test_malformed_json_is_detected(self):
        self.log_path.write_text(
            '{"category": "Заявка", broken json}\n',
            encoding="utf-8"
        )

        result, output = self.run_verification()

        self.assertFalse(result)
        self.assertIn("Ошибка проверки журнала", output)


if __name__ == "__main__":
    unittest.main()
