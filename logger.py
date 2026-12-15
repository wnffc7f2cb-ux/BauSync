"""
Журнал событий с SHA-256 хэш-цепочкой (F5, F6)
"""
import json
import hashlib
import os
from datetime import datetime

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


def write_log(category, result):
    os.makedirs("logs", exist_ok=True)

    previous_hash = "0" * 64

    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r", encoding="utf-8") as file:
            lines = file.readlines()
            if lines:
                last_event = json.loads(lines[-1])
                previous_hash = last_event.get("hash", "0" * 64)

    event = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "category": category,
        "result": result
    }

    event["hash"] = calculate_hash(event, previous_hash)

    with open(LOG_FILE, "a", encoding="utf-8") as file:
        file.write(json.dumps(event, ensure_ascii=False) + "\n")

    print(f"📝 Событие записано в журнал: {category}")