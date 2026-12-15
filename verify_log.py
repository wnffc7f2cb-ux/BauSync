"""
Проверка целостности журнала событий (F6)
"""
import json
import hashlib
import os

LOG_FILE = "logs/events.jsonl"


def calculate_hash(event, previous_hash):
    event_string = json.dumps(
        event,
        ensure_ascii=False,
        sort_keys=True
    )
    return hashlib.sha256(
        (previous_hash + event_string).encode("utf-8")
    ).hexdigest()


def verify_log():
    if not os.path.exists(LOG_FILE):
        print("❌ Журнал пока не создан.")
        return False

    previous_hash = "0" * 64

    try:
        with open(LOG_FILE, "r", encoding="utf-8") as file:
            for line_number, line in enumerate(file, start=1):
                if not line.strip():
                    continue

                event = json.loads(line)

                if "hash" not in event:
                    print(f"❌ Отсутствует хэш в записи {line_number}")
                    return False

                current_hash = event.pop("hash")
                expected_hash = calculate_hash(event, previous_hash)

                if current_hash != expected_hash:
                    print(f"🚨 ЖУРНАЛ ПОВРЕЖДЁН!")
                    print(f"   Ошибка в записи {line_number}")
                    return False

                previous_hash = current_hash

        print("✅ Журнал не повреждён.")
        print(f"✅ Все записи успешно проверены.")
        return True

    except (OSError, json.JSONDecodeError, KeyError) as error:
        print(f"❌ Ошибка проверки журнала: {error}")
        return False


if __name__ == "__main__":
    verify_log()