
"""
Анализ журнала BauSync.

1. Чтение журнала событий.
2. Проверка SHA-256 хэш-цепочки.
3. Подсчёт повреждённых записей.
4. Статистика по категориям и результатам.
5. Статистика по дням.
6. Поиск самого длинного промежутка между событиями.
7. Экспорт отчёта в CSV.

Исходный журнал не изменяется.
"""

import os
import json
import csv
from collections import Counter
from datetime import datetime

from logger import LOG_FILE, INITIAL_HASH, calculate_hash


LOG_DIR = os.path.dirname(LOG_FILE)
CSV_FILE = os.path.join(LOG_DIR, "events_analysis.csv")


def read_log():
    """Читает журнал и обнаруживает повреждённые строки."""

    records = []
    damaged_lines = []

    if not os.path.exists(LOG_FILE):
        print("Журнал отсутствует.")
        return None, None

    with open(LOG_FILE, "r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            try:
                event = json.loads(line)

                if not isinstance(event, dict):
                    raise ValueError("Запись не является объектом JSON")

                # Номер строки хранится отдельно от события.
                records.append({
                    "line_number": line_number,
                    "event": event
                })

            except (json.JSONDecodeError, ValueError) as error:
                damaged_lines.append({
                    "line": line_number,
                    "error": str(error)
                })

    return records, damaged_lines


def verify_chain(records, damaged_lines):
    """Проверяет хэши и связи событий."""

    results = []
    previous_hash = INITIAL_HASH
    chain_broken = False

    damaged_numbers = {
        item["line"] for item in damaged_lines
    }

    for record in records:

        line_number = record["line_number"]
        event = record["event"]

        # Если перед этой записью была повреждённая строка,
        # дальнейшую цепочку подтвердить нельзя.
        if any(
            damaged_number < line_number
            for damaged_number in damaged_numbers
        ):
            chain_broken = True

        expected_hash = calculate_hash(event)
        stored_hash = event.get("hash")

        hash_valid = stored_hash == expected_hash
        link_valid = event.get("prev_hash") == previous_hash

        if not hash_valid or not link_valid:
            chain_broken = True

        event_valid = (
            hash_valid
            and link_valid
            and not chain_broken
        )

        results.append({
            "hash_valid": hash_valid,
            "link_valid": link_valid,
            "event_valid": event_valid
        })

        previous_hash = (
            stored_hash if isinstance(stored_hash, str) else None
        )

    return results


def parse_event_time(event):
    """Преобразует поле time в дату."""

    value = event.get("time")

    if not value:
        return None

    try:
        return datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def show_statistics(records):
    """Выводит статистику журнала."""

    categories = Counter()
    results = Counter()
    dates = Counter()

    for record in records:

        event = record["event"]

        categories[str(event.get("category", "Не указана"))] += 1
        results[str(event.get("result", "Не указан"))] += 1

        event_time = parse_event_time(event)

        if event_time:
            dates[event_time.date().isoformat()] += 1

    print("\n========== СТАТИСТИКА ПО КАТЕГОРИЯМ ==========")

    for category, count in categories.most_common():
        print(f"{category}: {count}")

    print("\n========== СТАТИСТИКА ПО РЕЗУЛЬТАТАМ ==========")

    for result, count in results.most_common():
        print(f"{result}: {count}")

    print("\n========== СОБЫТИЯ ПО ДНЯМ ==========")

    for date, count in sorted(dates.items()):
        print(f"{date}: {count}")


def find_longest_interval(records):
    """Находит самый длинный промежуток между событиями."""

    longest_interval = None
    longest_pair = None

    previous_event = None
    previous_time = None

    for record in records:

        event = record["event"]
        current_time = parse_event_time(event)

        if current_time is None:
            continue

        if previous_time is not None:

            same_timezone_type = (
                (current_time.tzinfo is None)
                == (previous_time.tzinfo is None)
            )

            if not same_timezone_type:
                previous_event = event
                previous_time = current_time
                continue

            interval = (
                current_time - previous_time
            ).total_seconds()

            if interval >= 0 and (
                longest_interval is None
                or interval > longest_interval
            ):
                longest_interval = interval
                longest_pair = (previous_event, event)

        previous_event = event
        previous_time = current_time

    print("\n========== САМЫЙ ДОЛГИЙ ПРОМЕЖУТОК ==========")

    if longest_interval is None:
        print("Недостаточно данных для расчёта.")
        return

    first, second = longest_pair

    print(
        f"Первое событие: {first.get('category')} — "
        f"{first.get('result')}"
    )

    print(
        f"Следующее событие: {second.get('category')} — "
        f"{second.get('result')}"
    )

    print(f"Длительность: {longest_interval:.1f} секунд")


def export_csv(records, verification):
    """Экспортирует результаты анализа в CSV."""

    os.makedirs(LOG_DIR, exist_ok=True)

    with open(
        CSV_FILE,
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        writer = csv.writer(file, delimiter=";")

        writer.writerow([
            "Номер строки",
            "Время",
            "Категория",
            "Результат",
            "Предыдущий хэш",
            "Хэш",
            "Хэш корректен",
            "Связь корректна",
            "Запись подтверждена"
        ])

        for record, check in zip(records, verification):

            event = record["event"]

            writer.writerow([
                record["line_number"],
                event.get("time", ""),
                event.get("category", ""),
                event.get("result", ""),
                event.get("prev_hash", ""),
                event.get("hash", ""),
                "Да" if check["hash_valid"] else "Нет",
                "Да" if check["link_valid"] else "Нет",
                "Да" if check["event_valid"] else "Нет"
            ])

    print("\nCSV-отчёт создан:")
    print(CSV_FILE)


def analyze_log():

    print("\n===================================")
    print("       АНАЛИЗ ЖУРНАЛА BAUSYNC")
    print("===================================")

    records, damaged_lines = read_log()

    if records is None:
        return

    print(f"\nВсего прочитано событий: {len(records)}")
    print(f"Повреждённых строк: {len(damaged_lines)}")

    if damaged_lines:
        print("\nОбнаружены повреждённые строки:")

        for item in damaged_lines:
            print(
                f"Строка {item['line']}: {item['error']}"
            )

    verification = verify_chain(records, damaged_lines)

    valid_hashes = sum(
        1 for item in verification if item["hash_valid"]
    )

    valid_links = sum(
        1 for item in verification if item["link_valid"]
    )

    confirmed_events = sum(
        1 for item in verification if item["event_valid"]
    )

    print("\n========== ПРОВЕРКА SHA-256 ==========")

    print(f"Корректных хэшей: {valid_hashes}")
    print(f"Корректных связей: {valid_links}")
    print(f"Подтверждённых записей: {confirmed_events}")

    if not damaged_lines and confirmed_events == len(records):
        print("\nЦелостность хэш-цепочки подтверждена.")
    else:
        print("\nВНИМАНИЕ: целостность журнала не подтверждена.")

    show_statistics(records)

    find_longest_interval(records)

    export_csv(records, verification)

    print("\n===================================")
    print("          АНАЛИЗ ЗАВЕРШЁН")
    print("===================================")


if __name__ == "__main__":
    analyze_log()
