
import json
import hashlib
import os
import threading
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "events.jsonl")

_lock = threading.Lock()
INITIAL_HASH = ""


def calculate_hash(event):
    """Рассчитывает хэш события без поля hash."""
    data = dict(event)
    data.pop("hash", None)

    raw = json.dumps(
        data,
        ensure_ascii=False,
        sort_keys=True
    )

    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_last_hash():
    """Получает хэш последнего события."""
    if not os.path.exists(LOG_FILE):
        return INITIAL_HASH

    with open(LOG_FILE, "r", encoding="utf-8") as file:
        lines = [line.strip() for line in file if line.strip()]

    if not lines:
        return INITIAL_HASH

    last_event = json.loads(lines[-1])
    return last_event["hash"]


def write_log(category, result):
    """Записывает событие в журнал с хэш-цепочкой."""
    try:
        os.makedirs(LOG_DIR, exist_ok=True)

        with _lock:
            previous_hash = get_last_hash()

            event = {
                "time": datetime.now().isoformat(timespec="seconds"),
                "category": str(category),
                "result": str(result),
                "prev_hash": previous_hash
            }

            event["hash"] = calculate_hash(event)

            with open(LOG_FILE, "a", encoding="utf-8") as file:
                file.write(
                    json.dumps(event, ensure_ascii=False) + "\n"
                )

        print(f"Событие записано: {category}")
        return True

    except Exception as error:
        print(f"Ошибка записи журнала: {error}")
        return False
