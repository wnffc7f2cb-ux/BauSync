"""
Хранение заявок на консультации BauSync.
Поддерживает создание, чтение и изменение заявок.
"""

import json
import os
import uuid
import tempfile
import threading
from dataclasses import dataclass, asdict, field
from datetime import datetime
from typing import Optional


# Пути строятся относительно папки проекта, а не места запуска программы.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
REQUESTS_FILE = os.path.join(DATA_DIR, "requests.json")

# Защита от одновременной записи из разных обработчиков внутри одного процесса.
FILE_LOCK = threading.RLock()


def current_time():
    """Возвращает текущую дату и время."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class ConsultationRequest:
    """Заявка студента на групповую консультацию."""

    student: str
    group: str
    teacher: str
    subject: str
    participants: str
    format_type: str
    date: str
    time: str

    student_telegram_id: Optional[int] = None

    request_id: str = field(
        default_factory=lambda: uuid.uuid4().hex[:12]
    )
    status: str = "Ожидает подтверждения"
    created_at: str = field(default_factory=current_time)

    proposed_date: Optional[str] = None
    proposed_time: Optional[str] = None
    teacher_comment: Optional[str] = None

    def to_dict(self):
        """Преобразует заявку в словарь для сохранения в JSON."""
        return asdict(self)


def _ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def _read_all():
    """
    Читает все заявки.

    Если файла ещё нет, возвращает пустой список.
    Если JSON повреждён, сообщает об ошибке, а не затирает данные.
    """
    _ensure_data_dir()

    if not os.path.exists(REQUESTS_FILE):
        return []

    with open(REQUESTS_FILE, "r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, list):
        raise ValueError(
            "Файл requests.json должен содержать список заявок."
        )

    return data


def _write_all(requests):
    """Безопасно записывает заявки через временный файл."""
    _ensure_data_dir()

    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=DATA_DIR,
            suffix=".tmp",
            delete=False
        ) as temp_file:
            json.dump(
                requests,
                temp_file,
                ensure_ascii=False,
                indent=4
            )
            temp_file.flush()
            os.fsync(temp_file.fileno())
            temp_path = temp_file.name

        os.replace(temp_path, REQUESTS_FILE)

    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def save_request(request):
    """
    Сохраняет новую заявку.

    Принимает ConsultationRequest или обычный словарь.
    Возвращает True при успешном сохранении.
    """
    if isinstance(request, ConsultationRequest):
        request_data = request.to_dict()
    elif isinstance(request, dict):
        request_data = dict(request)
    else:
        raise TypeError(
            "В save_request нужно передать заявку или словарь."
        )

    if not request_data.get("request_id"):
        request_data["request_id"] = uuid.uuid4().hex[:12]

    if not request_data.get("created_at"):
        request_data["created_at"] = current_time()

    with FILE_LOCK:
        requests = _read_all()

        # Не допускаем случайного повторного сохранения одной заявки.
        if any(
            item.get("request_id") == request_data["request_id"]
            for item in requests
            if isinstance(item, dict)
        ):
            return False

        requests.append(request_data)
        _write_all(requests)

    return True


def load_requests():
    """Возвращает список всех заявок в виде словарей."""
    with FILE_LOCK:
        return _read_all()


def get_request_by_id(request_id):
    """Находит заявку по её номеру. Если её нет, возвращает None."""
    with FILE_LOCK:
        requests = _read_all()

        for request in requests:
            if (
                isinstance(request, dict)
                and str(request.get("request_id")) == str(request_id)
            ):
                return request

    return None


def _update_request(request_id, changes):
    """Внутренняя функция для изменения одной заявки."""
    with FILE_LOCK:
        requests = _read_all()

        for request in requests:
            if (
                isinstance(request, dict)
                and str(request.get("request_id")) == str(request_id)
            ):
                request.update(changes)
                _write_all(requests)
                return True

    return False


def update_request_status(request_id, status):
    """Изменяет статус заявки."""
    return _update_request(
        request_id,
        {"status": status}
    )


def update_request_comment(request_id, comment):
    """Сохраняет комментарий преподавателя."""
    return _update_request(
        request_id,
        {"teacher_comment": comment}
    )


def update_request_proposal(
    request_id,
    proposed_date=None,
    proposed_time=None,
    comment=None,
    **kwargs
):
    """
    Сохраняет предложенные преподавателем дату и время.

    Дополнительно принимает date/time вместо proposed_date/proposed_time,
    если старый код передаёт такие названия.
    """
    if proposed_date is None:
        proposed_date = kwargs.get("date")

    if proposed_time is None:
        proposed_time = kwargs.get("time")

    changes = {
        "proposed_date": proposed_date,
        "proposed_time": proposed_time,
        "status": "Преподаватель предложил другое время"
    }

    if comment is not None:
        changes["teacher_comment"] = comment

    return _update_request(request_id, changes)


def accept_proposal(request_id):
    """
    Принимает предложение преподавателя.

    Переносит предложенные дату и время в основные поля заявки.
    Не меняет заявку, если предложение отсутствует.
    """
    with FILE_LOCK:
        requests = _read_all()

        for request in requests:
            if (
                isinstance(request, dict)
                and str(request.get("request_id")) == str(request_id)
            ):
                proposed_date = request.get("proposed_date")
                proposed_time = request.get("proposed_time")

                if not proposed_date or not proposed_time:
                    return False

                request["date"] = proposed_date
                request["time"] = proposed_time
                request["status"] = "Студент принял предложенное время"

                _write_all(requests)
                return True

    return False