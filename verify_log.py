
import json
import os

from logger import LOG_FILE, INITIAL_HASH, calculate_hash


def verify():
    if not os.path.exists(LOG_FILE):
        print("Журнал отсутствует.")
        return True

    previous_hash = INITIAL_HASH
    count = 0

    try:
        with open(LOG_FILE, "r", encoding="utf-8") as file:
            for line_number, line in enumerate(file, start=1):
                if not line.strip():
                    continue

                event = json.loads(line)

                if not isinstance(event, dict):
                    print(f"Ошибка: строка {line_number} не является объектом.")
                    return False

                if event.get("prev_hash") != previous_hash:
                    print(f"Ошибка цепочки в строке {line_number}.")
                    return False

                expected_hash = calculate_hash(event)

                if event.get("hash") != expected_hash:
                    print(f"Неверный хэш в строке {line_number}.")
                    return False

                previous_hash = event["hash"]
                count += 1

        print(f"Проверка успешна. Событий: {count}")
        print("Целостность хэш-цепочки подтверждена.")
        return True

    except Exception as error:
        print(f"Ошибка проверки журнала: {error}")
        return False


if __name__ == "__main__":
    verify()
