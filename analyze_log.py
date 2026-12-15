"""
Анализ журнала BauSync: выгрузка CSV + поиск самого долгого перехода.
Не меняет журнал и хэш-цепочку — только читает.
"""
import json
import csv
import os
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(BASE_DIR, "logs", "events.jsonl")
CSV_FILE = os.path.join(BASE_DIR, "logs", "events_analysis.csv")


def analyze_log():
    if not os.path.exists(LOG_FILE):
        print("❌ Журнал не найден. Сначала поработай с ботом (создай пару заявок).")
        return

    events = []
    with open(LOG_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    print(f"📊 Всего событий в журнале: {len(events)}")

    # Выгрузка CSV (case_id, activity, timestamp — как требует ТЗ)
    with open(CSV_FILE, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["timestamp", "case_id", "activity", "category", "action"])
        for e in events:
            writer.writerow([
                e.get("timestamp", ""),
                e.get("case_id", "general"),
                f"{e.get('category', '?')}: {e.get('action', '?')}",
                e.get("category", ""),
                e.get("action", ""),
            ])
    print(f"✅ CSV выгружен: {CSV_FILE}")

    # Самый долгий переход между событиями
    max_delay, max_transition = 0, ""
    for i in range(1, len(events)):
        try:
            t1 = datetime.fromisoformat(events[i - 1]["timestamp"])
            t2 = datetime.fromisoformat(events[i]["timestamp"])
            delay = (t2 - t1).total_seconds()
            if delay > max_delay:
                max_delay = delay
                max_transition = (f"{events[i-1].get('category')}:{events[i-1].get('action')} "
                                  f"→ {events[i].get('category')}:{events[i].get('action')}")
        except (KeyError, ValueError):
            continue

    if max_transition:
        print(f"\n⏱ Самый долгий переход: {max_transition}")
        print(f"⏱ Длительность: {max_delay:.1f} сек")

    # Статистика по категориям
    cats = {}
    for e in events:
        c = e.get("category", "?")
        cats[c] = cats.get(c, 0) + 1
    print("\n📈 Категории:")
    for c, n in sorted(cats.items(), key=lambda x: x[1], reverse=True):
        print(f"   {c}: {n}")


if __name__ == "__main__":
    analyze_log()