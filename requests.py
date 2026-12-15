"""
Модель заявки на консультацию с поддержкой предложений и комментариев преподавателя
"""
import json
import os
import uuid
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
REQUESTS_FILE = os.path.join(DATA_DIR, "requests.json")


class ConsultationRequest:
    def __init__(
            self,
            student,
            group,
            teacher,
            subject,
            participants,
            format_type,
            date,
            time
    ):
        self.request_id = str(uuid.uuid4())[:8]
        self.student = student
        self.group = group
        self.teacher = teacher
        self.subject = subject
        self.participants = participants
        self.format_type = format_type
        self.date = date
        self.time = time
        self.status = "Ожидает согласования"
        self.created_at = datetime.now().isoformat(timespec="seconds")
        self.student_telegram_id = None

        # Поля для предложений и комментариев преподавателя
        self.proposed_date = None
        self.proposed_time = None
        self.teacher_comment = None  # Комментарий преподавателя

    def to_dict(self):
        return {
            "request_id": self.request_id,
            "student": self.student,
            "group": self.group,
            "teacher": self.teacher,
            "subject": self.subject,
            "participants": self.participants,
            "format_type": self.format_type,
            "date": self.date,
            "time": self.time,
            "status": self.status,
            "created_at": self.created_at,
            "student_telegram_id": self.student_telegram_id,
            "proposed_date": self.proposed_date,
            "proposed_time": self.proposed_time,
            "teacher_comment": self.teacher_comment
        }


def save_request(request):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        requests = []

        if os.path.exists(REQUESTS_FILE):
            with open(REQUESTS_FILE, "r", encoding="utf-8") as file:
                requests = json.load(file)
            if not isinstance(requests, list):
                return False

        requests.append(request.to_dict())

        with open(REQUESTS_FILE, "w", encoding="utf-8") as file:
            json.dump(requests, file, ensure_ascii=False, indent=4)

        print(f"Заявка сохранена: {request.request_id}")
        return True
    except Exception as error:
        print("Ошибка сохранения заявки:", error)
        return False


def load_requests():
    try:
        if os.path.exists(REQUESTS_FILE):
            with open(REQUESTS_FILE, "r", encoding="utf-8") as file:
                return json.load(file)
        return []
    except Exception as e:
        print(f"Ошибка загрузки заявок: {e}")
        return []


def get_request_by_id(request_id):
    """Получает заявку по ID"""
    requests = load_requests()
    for req in requests:
        if req["request_id"] == request_id:
            return req
    return None


def update_request_status(request_id, new_status):
    try:
        requests = load_requests()
        for req in requests:
            if req["request_id"] == request_id:
                req["status"] = new_status
                break

        with open(REQUESTS_FILE, "w", encoding="utf-8") as file:
            json.dump(requests, file, ensure_ascii=False, indent=4)

        return True
    except Exception as e:
        print(f"Ошибка обновления статуса: {e}")
        return False


def update_request_comment(request_id, comment):
    """Обновляет комментарий преподавателя к заявке"""
    try:
        requests = load_requests()
        for req in requests:
            if req["request_id"] == request_id:
                req["teacher_comment"] = comment
                break

        with open(REQUESTS_FILE, "w", encoding="utf-8") as file:
            json.dump(requests, file, ensure_ascii=False, indent=4)

        return True
    except Exception as e:
        print(f"Ошибка обновления комментария: {e}")
        return False


def update_request_proposal(request_id, proposed_date, proposed_time, teacher_comment):
    """Обновляет предложение преподавателя (новое время + комментарий)"""
    try:
        requests = load_requests()
        for req in requests:
            if req["request_id"] == request_id:
                req["proposed_date"] = proposed_date
                req["proposed_time"] = proposed_time
                req["teacher_comment"] = teacher_comment
                req["status"] = "Предложено другое время"
                break

        with open(REQUESTS_FILE, "w", encoding="utf-8") as file:
            json.dump(requests, file, ensure_ascii=False, indent=4)

        return True
    except Exception as e:
        print(f"Ошибка обновления предложения: {e}")
        return False


def accept_proposal(request_id):
    """Студент принимает предложение — оно становится новым временем"""
    try:
        requests = load_requests()
        for req in requests:
            if req["request_id"] == request_id:
                if req.get("proposed_date"):
                    req["date"] = req["proposed_date"]
                if req.get("proposed_time"):
                    req["time"] = req["proposed_time"]
                req["status"] = "Одобрено"
                req["proposed_date"] = None
                req["proposed_time"] = None
                break

        with open(REQUESTS_FILE, "w", encoding="utf-8") as file:
            json.dump(requests, file, ensure_ascii=False, indent=4)

        return True
    except Exception as e:
        print(f"Ошибка принятия предложения: {e}")
        return False