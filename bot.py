
"""
🎓 BauSync — Telegram-бот для организации групповых консультаций.
"""

import asyncio
import html
import json
import logging
import os

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    CallbackQuery,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardRemove,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)

from requests import (
    ConsultationRequest,
    save_request,
    load_requests,
    get_request_by_id,
    update_request_status,
    update_request_proposal,
    accept_proposal,
    update_request_comment,
)

from logger import write_log
from knowledge_base import find_answer, FAQ, classify
from ai_assistant import ask_ai
from config import ADMIN_ID, RISKY_KEYWORDS


# =========================================================
# ⚙️ НАСТРОЙКИ
# =========================================================

BOT_TOKEN = os.getenv("BOT_TOKEN")

if not BOT_TOKEN:
    raise RuntimeError(
        "❌ Не найдена переменная BOT_TOKEN. "
        "Добавь её в Environment variables в PyCharm."
    )

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEACHERS_FILE = os.path.join(BASE_DIR, "teachers.json")
DATA_DIR = os.path.join(BASE_DIR, "data")
ACTIVE_CHATS_FILE = os.path.join(DATA_DIR, "active_chats.json")

os.makedirs(DATA_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)

dp = Dispatcher(storage=MemoryStorage())


# =========================================================
# 🧩 СОСТОЯНИЯ ДИАЛОГОВ
# =========================================================

class RequestForm(StatesGroup):
    student = State()
    group = State()
    teacher = State()
    subject = State()
    participants = State()
    format_type = State()
    day_of_week = State()
    time = State()


class TeacherDecision(StatesGroup):
    rejection_reason = State()
    proposal_date = State()
    proposal_time = State()
    proposal_comment = State()


class AdminChat(StatesGroup):
    chatting = State()


class ComplaintForm(StatesGroup):
    description = State()


# =========================================================
# ⌨️ КЛАВИАТУРЫ
# =========================================================

main_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📝 Записаться на консультацию")],
        [KeyboardButton(text="📚 Расписание преподавателей")],
        [KeyboardButton(text="❓ Задать вопрос")],
        [KeyboardButton(text="⚠️ Сообщить о проблеме")],
    ],
    resize_keyboard=True
)

format_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🏫 Очно")],
        [KeyboardButton(text="💻 Онлайн")],
        [KeyboardButton(text="❌ Отмена")],
    ],
    resize_keyboard=True
)


def request_actions_keyboard(request_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Подтвердить",
                    callback_data=f"approve:{request_id}"
                ),
                InlineKeyboardButton(
                    text="❌ Отклонить",
                    callback_data=f"reject:{request_id}"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🕒 Предложить другое время",
                    callback_data=f"propose:{request_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="💬 Написать студенту",
                    callback_data=f"chat:{request_id}"
                )
            ],
        ]
    )


def student_proposal_keyboard(request_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Принять",
                    callback_data=f"accept:{request_id}"
                ),
                InlineKeyboardButton(
                    text="❌ Отказаться",
                    callback_data=f"decline:{request_id}"
                ),
            ]
        ]
    )


def complaint_keyboard(student_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💬 Ответить студенту",
                    callback_data=f"studentchat:{student_id}"
                )
            ]
        ]
    )


# =========================================================
# 👨‍🏫 РАБОТА С ПРЕПОДАВАТЕЛЯМИ
# =========================================================

def load_teachers():
    if not os.path.exists(TEACHERS_FILE):
        logging.error("❌ Файл teachers.json не найден.")
        return []

    try:
        with open(TEACHERS_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        teachers = data.get("teachers", [])

        if not isinstance(teachers, list):
            logging.error("Некорректный формат teachers.json.")
            return []

        return teachers

    except (json.JSONDecodeError, OSError):
        logging.exception("Не удалось прочитать teachers.json.")
        return []


def get_teacher_by_name(name):
    for teacher in load_teachers():
        if teacher.get("name") == name:
            return teacher

    return None


def teacher_is_authorized(user_id, teacher_name):
    teacher = get_teacher_by_name(teacher_name)

    if not teacher:
        return False

    teacher_id = teacher.get("telegram_id")

    try:
        return (
            teacher_id is not None
            and int(teacher_id) == int(user_id)
        )
    except (TypeError, ValueError):
        return False


def can_manage_request(user_id, request):
    if ADMIN_ID and int(user_id) == int(ADMIN_ID):
        return True

    return teacher_is_authorized(
        user_id,
        request.get("teacher", "")
    )


def escape(value):
    return html.escape(str(value if value is not None else ""))


# =========================================================
# 💬 АКТИВНЫЕ ДИАЛОГИ
# =========================================================

def load_active_chats():
    if not os.path.exists(ACTIVE_CHATS_FILE):
        return {}

    try:
        with open(ACTIVE_CHATS_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        return data if isinstance(data, dict) else {}

    except (json.JSONDecodeError, OSError):
        logging.exception("Не удалось прочитать active_chats.json")
        return {}


def save_active_chats(chats):
    temp_file = ACTIVE_CHATS_FILE + ".tmp"

    with open(temp_file, "w", encoding="utf-8") as file:
        json.dump(chats, file, ensure_ascii=False, indent=4)
        file.flush()
        os.fsync(file.fileno())

    os.replace(temp_file, ACTIVE_CHATS_FILE)


def start_active_chat(student_id, request_id):
    chats = load_active_chats()

    chats[str(student_id)] = {
        "request_id": str(request_id),
        "admin_id": int(ADMIN_ID),
    }

    save_active_chats(chats)


def stop_active_chat(student_id):
    chats = load_active_chats()
    chats.pop(str(student_id), None)
    save_active_chats(chats)


# =========================================================
# 🔔 УВЕДОМЛЕНИЯ
# =========================================================

async def notify_admin_about_request(request):
    if not ADMIN_ID:
        logging.error("ADMIN_ID не задан.")
        return False

    text = (
        "🔔 <b>НОВАЯ ЗАЯВКА BAUSYNC</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"🆔 <b>Номер:</b> {escape(request.request_id)}\n\n"
        f"👩‍🎓 <b>Студент:</b> {escape(request.student)}\n"
        f"👥 <b>Группа:</b> {escape(request.group)}\n"
        f"👨‍🏫 <b>Преподаватель:</b> {escape(request.teacher)}\n"
        f"📚 <b>Дисциплина:</b> {escape(request.subject)}\n"
        f"👥 <b>Участники:</b> {escape(request.participants)}\n\n"
        f"📍 <b>Формат:</b> {escape(request.format_type)}\n"
        f"📅 <b>День:</b> {escape(request.date)}\n"
        f"🕒 <b>Время:</b> {escape(request.time)}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "⚙️ <i>Выберите действие:</i>"
    )

    try:
        await bot.send_message(
            ADMIN_ID,
            text,
            reply_markup=request_actions_keyboard(request.request_id)
        )
        return True

    except Exception:
        logging.exception("Не удалось отправить заявку администратору.")
        return False


async def notify_teacher_about_request(request):
    teacher = get_teacher_by_name(request.teacher)

    if not teacher or not teacher.get("telegram_id"):
        return False

    try:
        teacher_id = int(teacher["telegram_id"])

        text = (
            "🎓 <b>BAUSYNC — НОВАЯ ЗАЯВКА</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"🆔 <b>Номер:</b> {escape(request.request_id)}\n"
            f"👩‍🎓 <b>Студент:</b> {escape(request.student)}\n"
            f"👥 <b>Группа:</b> {escape(request.group)}\n"
            f"📚 <b>Дисциплина:</b> {escape(request.subject)}\n"
            f"👥 <b>Участники:</b> {escape(request.participants)}\n"
            f"📍 <b>Формат:</b> {escape(request.format_type)}\n"
            f"📅 <b>День:</b> {escape(request.date)}\n"
            f"🕒 <b>Время:</b> {escape(request.time)}\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "⚙️ <i>Выберите действие:</i>"
        )

        await bot.send_message(
            teacher_id,
            text,
            reply_markup=request_actions_keyboard(request.request_id)
        )

        return True

    except Exception:
        logging.exception("Не удалось отправить заявку преподавателю.")
        return False


async def notify_admin_about_message(student_id, description, category):
    if not ADMIN_ID:
        logging.error("ADMIN_ID не задан. Обращение не отправлено.")
        return False

    text = (
        f"📩 <b>{escape(category)}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"👤 <b>Telegram ID:</b> <code>{student_id}</code>\n\n"
        f"💬 <b>Сообщение:</b>\n{escape(description)}\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "👇 <i>Нажмите кнопку, чтобы ответить студенту.</i>"
    )

    try:
        await bot.send_message(
            ADMIN_ID,
            text,
            reply_markup=complaint_keyboard(student_id)
        )
        return True

    except Exception:
        logging.exception("Не удалось передать сообщение администратору.")
        return False


# =========================================================
# 👋 СТАРТ И СЛУЖЕБНЫЕ КОМАНДЫ
# =========================================================

@dp.message(CommandStart())
async def start_command(message: Message, state: FSMContext):
    await state.clear()

    await message.answer(
        "🎓 <b>ДОБРО ПОЖАЛОВАТЬ В BAUSYNC!</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "✨ Твой помощник в организации групповых "
        "консультаций с преподавателями Бауманки.\n\n"
        "📝 <b>Запись на консультацию</b>\n"
        "Оставь заявку и выбери удобное время.\n\n"
        "📚 <b>Расписание преподавателей</b>\n"
        "Посмотри информацию о занятиях.\n\n"
        "💬 <b>Помощь и поддержка</b>\n"
        "Задай вопрос или сообщи о проблеме.\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🚀 <i>BauSync — консультации становятся проще!</i>",
        reply_markup=main_keyboard
    )


@dp.message(Command("myid"))
async def my_id_command(message: Message):
    await message.answer(
        "🆔 <b>ТВОЙ TELEGRAM ID</b>\n\n"
        f"<code>{message.from_user.id}</code>\n\n"
        "📌 Используй этот номер для настройки администратора.",
    )


@dp.message(Command("cancel"))
@dp.message(F.text == "❌ Отмена")
async def cancel_command(message: Message, state: FSMContext):
    await state.clear()

    await message.answer(
        "❌ <b>Действие отменено.</b>\n\n"
        "✨ Ты вернулся в главное меню.",
        reply_markup=main_keyboard
    )


@dp.message(Command("stop_chat"))
async def stop_chat_command(message: Message, state: FSMContext):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        await message.answer("⛔ Эта команда доступна только администратору.")
        return

    data = await state.get_data()
    student_id = data.get("student_id")

    if not student_id:
        await message.answer(
            "ℹ️ У тебя нет открытого диалога в этом чате."
        )
        return

    stop_active_chat(student_id)
    await state.clear()

    try:
        await bot.send_message(
            int(student_id),
            "🔔 <b>Диалог с администратором завершён.</b>\n\n"
            "Спасибо за обращение! ✨",
        )
    except Exception:
        logging.exception("Не удалось уведомить студента.")

    await message.answer(
        "✅ <b>Диалог завершён.</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "💬 Ты можешь открыть другой диалог из уведомления.",
        reply_markup=main_keyboard
    )


# =========================================================
# 📝 СОЗДАНИЕ ЗАЯВКИ
# =========================================================

@dp.message(F.text == "📝 Записаться на консультацию")
async def request_start(message: Message, state: FSMContext):
    await state.clear()

    await state.update_data(
        student_telegram_id=message.from_user.id
    )

    await state.set_state(RequestForm.student)

    await message.answer(
        "📝 <b>СОЗДАНИЕ ЗАЯВКИ</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "👋 Давай организуем консультацию!\n\n"
        "✍️ Для начала напиши своё имя и фамилию.",
        reply_markup=ReplyKeyboardRemove()
    )


@dp.message(RequestForm.student)
async def request_student(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("✍️ Пожалуйста, отправь ответ текстом.")
        return

    await state.update_data(student=message.text.strip())
    await state.set_state(RequestForm.group)

    await message.answer(
        "👥 <b>ТВОЯ УЧЕБНАЯ ГРУППА</b>\n\n"
        "Напиши название своей группы."
    )


@dp.message(RequestForm.group)
async def request_group(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("✍️ Напиши название группы текстом.")
        return

    await state.update_data(group=message.text.strip())

    teachers = [
        teacher for teacher in load_teachers()
        if teacher.get("name")
    ]

    if not teachers:
        await state.clear()

        await message.answer(
            "⚠️ <b>Список преподавателей недоступен.</b>\n\n"
            "Попробуй позже или сообщи администратору.",
            reply_markup=main_keyboard
        )
        return

    buttons = []

    for index, teacher in enumerate(teachers):
        buttons.append([
            InlineKeyboardButton(
                text=f"👨‍🏫 {teacher['name'][:55]}",
                callback_data=f"teacher:{index}"
            )
        ])

    await state.update_data(teacher_list=teachers)
    await state.set_state(RequestForm.teacher)

    await message.answer(
        "👨‍🏫 <b>ВЫБОР ПРЕПОДАВАТЕЛЯ</b>\n\n"
        "Выбери преподавателя из списка:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )


@dp.callback_query(RequestForm.teacher, F.data.startswith("teacher:"))
async def request_teacher(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    teachers = data.get("teacher_list", [])

    try:
        index = int(callback.data.split(":")[1])
        teacher = teachers[index]
    except (ValueError, IndexError, TypeError):
        await callback.answer(
            "⚠️ Преподаватель не найден.",
            show_alert=True
        )
        return

    await state.update_data(teacher=teacher["name"])
    await state.set_state(RequestForm.subject)

    await callback.message.edit_reply_markup(reply_markup=None)

    await callback.message.answer(
        f"✅ <b>Выбран преподаватель:</b>\n"
        f"👨‍🏫 {escape(teacher['name'])}\n\n"
        "📚 Теперь укажи дисциплину."
    )

    await callback.answer()


@dp.message(RequestForm.subject)
async def request_subject(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("✍️ Укажи дисциплину текстом.")
        return

    await state.update_data(subject=message.text.strip())
    await state.set_state(RequestForm.participants)

    await message.answer(
        "👥 <b>КОЛИЧЕСТВО УЧАСТНИКОВ</b>\n\n"
        "Сколько студентов планирует прийти?\n"
        "Например: 8 человек."
    )


@dp.message(RequestForm.participants)
async def request_participants(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("✍️ Укажи количество участников текстом.")
        return

    await state.update_data(participants=message.text.strip())
    await state.set_state(RequestForm.format_type)

    await message.answer(
        "📍 <b>ФОРМАТ КОНСУЛЬТАЦИИ</b>\n\n"
        "Выбери удобный вариант:",
        reply_markup=format_keyboard
    )


@dp.message(RequestForm.format_type)
async def request_format(message: Message, state: FSMContext):
    formats = {
        "🏫 Очно": "Очно",
        "💻 Онлайн": "Онлайн",
        "Очно": "Очно",
        "Онлайн": "Онлайн",
    }

    if message.text not in formats:
        await message.answer(
            "⚠️ Пожалуйста, выбери один из предложенных форматов."
        )
        return

    await state.update_data(format_type=formats[message.text])
    await state.set_state(RequestForm.day_of_week)

    await message.answer(
        "📅 <b>ЖЕЛАЕМЫЙ ДЕНЬ</b>\n\n"
        "Напиши день недели.\n"
        "Например: понедельник.",
        reply_markup=ReplyKeyboardRemove()
    )


@dp.message(RequestForm.day_of_week)
async def request_day(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("✍️ Напиши желаемый день текстом.")
        return

    await state.update_data(day_of_week=message.text.strip())
    await state.set_state(RequestForm.time)

    await message.answer(
        "🕒 <b>ЖЕЛАЕМОЕ ВРЕМЯ</b>\n\n"
        "Укажи удобное время.\n"
        "Например: 15:30."
    )


@dp.message(RequestForm.time)
async def request_time(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("✍️ Укажи время текстом.")
        return

    await state.update_data(time=message.text.strip())
    data = await state.get_data()

    try:
        request = ConsultationRequest(
            student=data["student"],
            group=data["group"],
            teacher=data["teacher"],
            subject=data["subject"],
            participants=data["participants"],
            format_type=data["format_type"],
            date=data["day_of_week"],
            time=data["time"],
            student_telegram_id=data["student_telegram_id"]
        )

        saved = save_request(request)

        if not saved:
            await state.clear()

            await message.answer(
                "⚠️ Не удалось сохранить заявку.\n"
                "Попробуй создать её ещё раз.",
                reply_markup=main_keyboard
            )
            return

        # Администратор получает каждую заявку.
        admin_notified = await notify_admin_about_request(request)

        # Преподаватель получает заявку, если у него есть Telegram ID.
        teacher_notified = await notify_teacher_about_request(request)

        write_log(
            "Заявка",
            "Заявка сохранена; уведомление администратору отправлено"
            if admin_notified else
            "Заявка сохранена; уведомление администратору не доставлено"
        )

        if admin_notified:
            result = (
                "✅ <b>ЗАЯВКА УСПЕШНО СОЗДАНА!</b>\n"
                "━━━━━━━━━━━━━━━━━━\n\n"
                "🔔 Информация отправлена администратору BauSync."
            )

            if teacher_notified:
                result += "\n👨‍🏫 Копия также отправлена преподавателю."

        elif teacher_notified:
            result = (
                "⚠️ <b>ЗАЯВКА СОХРАНЕНА</b>\n\n"
                "👨‍🏫 Она отправлена преподавателю, "
                "но уведомление администратора не доставлено."
            )

        else:
            result = (
                "⚠️ <b>ЗАЯВКА СОХРАНЕНА В СИСТЕМЕ</b>\n\n"
                "Но уведомления не удалось доставить. "
                "Сообщи администратору."
            )

        result += (
            "\n\n━━━━━━━━━━━━━━━━━━\n"
            f"🆔 <b>Номер заявки:</b> <code>{escape(request.request_id)}</code>\n\n"
            "✨ Спасибо за использование BauSync!"
        )

        await state.clear()

        await message.answer(
            result,
            reply_markup=main_keyboard
        )

    except Exception:
        logging.exception("Ошибка при создании заявки.")
        await state.clear()

        await message.answer(
            "⚠️ <b>Произошла ошибка.</b>\n\n"
            "Не удалось завершить создание заявки. "
            "Попробуй позже.",
            reply_markup=main_keyboard
        )


# =========================================================
# 👨‍🏫 ДЕЙСТВИЯ ПРЕПОДАВАТЕЛЯ И АДМИНИСТРАТОРА
# =========================================================

@dp.callback_query(F.data.startswith("approve:"))
async def approve_request(callback: CallbackQuery):
    request_id = callback.data.split(":", 1)[1]
    request = get_request_by_id(request_id)

    if not request:
        await callback.answer("⚠️ Заявка не найдена.", show_alert=True)
        return

    if not can_manage_request(callback.from_user.id, request):
        await callback.answer("⛔ Нет прав на эту заявку.", show_alert=True)
        return

    success = update_request_status(
        request_id,
        "Подтверждена преподавателем"
    )

    if not success:
        await callback.answer("⚠️ Не удалось изменить заявку.", show_alert=True)
        return

    write_log(
        "Решение преподавателя",
        "Заявка подтверждена уполномоченным пользователем"
    )

    student_id = request.get("student_telegram_id")

    if student_id:
        try:
            await bot.send_message(
                int(student_id),
                (
                    "🎉 <b>ВАША ЗАЯВКА ПОДТВЕРЖДЕНА!</b>\n\n"
                    f"🆔 Номер заявки: <code>{escape(request_id)}</code>\n"
                    "👨‍🏫 Преподаватель подтвердил консультацию.\n\n"
                    "✨ Следите за дальнейшими сообщениями BauSync!"
                )
            )
        except Exception:
            logging.exception("Не удалось уведомить студента.")

    await callback.message.answer(
        f"✅ Заявка <code>{escape(request_id)}</code> подтверждена."
    )

    await callback.answer("Заявка подтверждена!")


@dp.callback_query(F.data.startswith("reject:"))
async def reject_request_start(
    callback: CallbackQuery,
    state: FSMContext
):
    request_id = callback.data.split(":", 1)[1]
    request = get_request_by_id(request_id)

    if not request:
        await callback.answer("⚠️ Заявка не найдена.", show_alert=True)
        return

    if not can_manage_request(callback.from_user.id, request):
        await callback.answer("⛔ Нет прав на эту заявку.", show_alert=True)
        return

    await state.clear()
    await state.update_data(request_id=request_id)
    await state.set_state(TeacherDecision.rejection_reason)

    await callback.message.answer(
        f"❌ <b>ОТКЛОНЕНИЕ ЗАЯВКИ</b>\n\n"
        f"🆔 Номер: <code>{escape(request_id)}</code>\n\n"
        "✍️ Напиши причину отклонения."
    )

    await callback.answer()


@dp.message(TeacherDecision.rejection_reason)
async def reject_request_finish(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("✍️ Напиши причину текстом.")
        return

    data = await state.get_data()
    request_id = data.get("request_id")
    request = get_request_by_id(request_id)

    if not request or not can_manage_request(message.from_user.id, request):
        await state.clear()
        await message.answer("⛔ Заявка не найдена или нет прав.")
        return

    reason = message.text.strip()

    status_updated = update_request_status(
        request_id,
        "Отклонена преподавателем"
    )
    comment_updated = update_request_comment(request_id, reason)

    if not status_updated or not comment_updated:
        await message.answer("⚠️ Не удалось полностью сохранить решение.")
        await state.clear()
        return

    write_log(
        "Решение преподавателя",
        "Заявка отклонена; решение и комментарий сохранены"
    )

    student_id = request.get("student_telegram_id")

    if student_id:
        try:
            await bot.send_message(
                int(student_id),
                (
                    "❌ <b>ЗАЯВКА ОТКЛОНЕНА</b>\n\n"
                    f"🆔 Номер: <code>{escape(request_id)}</code>\n\n"
                    f"💬 <b>Комментарий:</b>\n{escape(reason)}"
                )
            )
        except Exception:
            logging.exception("Не удалось уведомить студента.")

    await state.clear()

    await message.answer(
        "✅ <b>Решение сохранено.</b>\n"
        "📩 Студенту отправлено уведомление."
    )


@dp.callback_query(F.data.startswith("propose:"))
async def propose_request_start(
    callback: CallbackQuery,
    state: FSMContext
):
    request_id = callback.data.split(":", 1)[1]
    request = get_request_by_id(request_id)

    if not request:
        await callback.answer("⚠️ Заявка не найдена.", show_alert=True)
        return

    if not can_manage_request(callback.from_user.id, request):
        await callback.answer("⛔ Нет прав на эту заявку.", show_alert=True)
        return

    await state.clear()
    await state.update_data(request_id=request_id)
    await state.set_state(TeacherDecision.proposal_date)

    await callback.message.answer(
        "🕒 <b>НОВОЕ ВРЕМЯ КОНСУЛЬТАЦИИ</b>\n\n"
        "📅 Напиши новую дату или день недели."
    )

    await callback.answer()


@dp.message(TeacherDecision.proposal_date)
async def proposal_date(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("✍️ Напиши дату текстом.")
        return

    await state.update_data(proposal_date=message.text.strip())
    await state.set_state(TeacherDecision.proposal_time)

    await message.answer(
        "🕒 Теперь напиши новое время."
    )


@dp.message(TeacherDecision.proposal_time)
async def proposal_time(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("✍️ Напиши время текстом.")
        return

    await state.update_data(proposal_time=message.text.strip())
    await state.set_state(TeacherDecision.proposal_comment)

    await message.answer(
        "💬 Добавь комментарий для студента "
        "или напиши «Нет»."
    )


@dp.message(TeacherDecision.proposal_comment)
async def proposal_comment(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("✍️ Отправь комментарий текстом.")
        return

    data = await state.get_data()
    request_id = data.get("request_id")
    request = get_request_by_id(request_id)

    if not request or not can_manage_request(message.from_user.id, request):
        await state.clear()
        await message.answer("⛔ Заявка не найдена или нет прав.")
        return

    comment = message.text.strip()

    if comment.lower() == "нет":
        comment = None

    success = update_request_proposal(
        request_id,
        proposed_date=data["proposal_date"],
        proposed_time=data["proposal_time"],
        comment=comment
    )

    if not success:
        await state.clear()
        await message.answer("⚠️ Не удалось сохранить предложение.")
        return

    write_log(
        "Предложение времени",
        "Преподаватель предложил студенту другое время"
    )

    student_id = request.get("student_telegram_id")
    delivered = False

    if student_id:
        text = (
            "🕒 <b>ПРЕПОДАВАТЕЛЬ ПРЕДЛОЖИЛ ДРУГОЕ ВРЕМЯ</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"🆔 <b>Заявка:</b> {escape(request_id)}\n"
            f"📅 <b>Новая дата:</b> {escape(data['proposal_date'])}\n"
            f"🕒 <b>Новое время:</b> {escape(data['proposal_time'])}\n"
        )

        if comment:
            text += f"\n💬 <b>Комментарий:</b> {escape(comment)}"

        text += "\n\n👇 Выбери, подходит ли тебе это время."

        try:
            await bot.send_message(
                int(student_id),
                text,
                reply_markup=student_proposal_keyboard(request_id)
            )
            delivered = True
        except Exception:
            logging.exception("Не удалось отправить предложение студенту.")

    await state.clear()

    if delivered:
        await message.answer(
            "✅ <b>Предложение сохранено и отправлено студенту.</b>"
        )
    else:
        await message.answer(
            "⚠️ Предложение сохранено, но уведомление студенту не доставлено."
        )


# =========================================================
# 👩‍🎓 ОТВЕТ СТУДЕНТА НА ПРЕДЛОЖЕНИЕ
# =========================================================

def student_owns_request(user_id, request):
    try:
        return (
            int(request.get("student_telegram_id")) == int(user_id)
        )
    except (TypeError, ValueError):
        return False


@dp.callback_query(F.data.startswith("accept:"))
async def accept_student_proposal(callback: CallbackQuery):
    request_id = callback.data.split(":", 1)[1]
    request = get_request_by_id(request_id)

    if not request:
        await callback.answer("⚠️ Заявка не найдена.", show_alert=True)
        return

    if not student_owns_request(callback.from_user.id, request):
        await callback.answer("⛔ Это не ваша заявка.", show_alert=True)
        return

    success = accept_proposal(request_id)

    if not success:
        await callback.answer(
            "⚠️ Предложение недоступно или уже обработано.",
            show_alert=True
        )
        return

    write_log(
        "Ответ студента",
        "Студент принял предложенное время"
    )

    await callback.message.edit_reply_markup(reply_markup=None)

    await callback.message.answer(
        "🎉 <b>НОВОЕ ВРЕМЯ ПРИНЯТО!</b>\n\n"
        "📅 Дата и время консультации обновлены.\n"
        "✨ Спасибо за использование BauSync!"
    )

    await callback.answer("Ответ сохранён!")


@dp.callback_query(F.data.startswith("decline:"))
async def decline_student_proposal(callback: CallbackQuery):
    request_id = callback.data.split(":", 1)[1]
    request = get_request_by_id(request_id)

    if not request:
        await callback.answer("⚠️ Заявка не найдена.", show_alert=True)
        return

    if not student_owns_request(callback.from_user.id, request):
        await callback.answer("⛔ Это не ваша заявка.", show_alert=True)
        return

    success = update_request_status(
        request_id,
        "Студент отказался от предложения"
    )

    if not success:
        await callback.answer("⚠️ Не удалось изменить заявку.", show_alert=True)
        return

    write_log(
        "Ответ студента",
        "Студент отказался от предложенного времени"
    )

    await callback.message.edit_reply_markup(reply_markup=None)

    await callback.message.answer(
        "❌ <b>Вы отказались от предложенного времени.</b>\n\n"
        "📝 При необходимости можно создать новую заявку."
    )

    await callback.answer("Ответ сохранён!")


# =========================================================
# 💬 ДИАЛОГ АДМИНИСТРАТОРА СО СТУДЕНТОМ
# =========================================================

@dp.callback_query(F.data.startswith("chat:"))
async def start_chat_from_request(
    callback: CallbackQuery,
    state: FSMContext
):
    if not ADMIN_ID or callback.from_user.id != ADMIN_ID:
        await callback.answer(
            "⛔ Начать диалог может только администратор.",
            show_alert=True
        )
        return

    request_id = callback.data.split(":", 1)[1]
    request = get_request_by_id(request_id)

    if not request:
        await callback.answer("⚠️ Заявка не найдена.", show_alert=True)
        return

    student_id = request.get("student_telegram_id")

    if not student_id:
        await callback.answer(
            "⚠️ У заявки нет Telegram ID студента.",
            show_alert=True
        )
        return

    try:
        await bot.send_message(
            int(student_id),
            "💬 <b>АДМИНИСТРАТОР BAUSYNC НА СВЯЗИ!</b>\n\n"
            f"Мы открыли диалог по заявке №{escape(request_id)}.\n"
            "Можешь отправить сообщение в ответ. ✨"
        )

        start_active_chat(student_id, request_id)

        await state.clear()
        await state.set_state(AdminChat.chatting)
        await state.update_data(student_id=int(student_id))

        await callback.message.answer(
            "💬 <b>ДИАЛОГ ОТКРЫТ</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"🆔 Заявка: <code>{escape(request_id)}</code>\n"
            f"👤 Telegram ID студента: <code>{student_id}</code>\n\n"
            "✍️ Отправляй сообщения обычным текстом.\n"
            "🛑 Для завершения используй /stop_chat."
        )

        await callback.answer("Диалог открыт!")

    except Exception:
        logging.exception("Не удалось открыть диалог.")
        await callback.answer(
            "⚠️ Не удалось написать студенту. "
            "Возможно, он ещё не запускал бота.",
            show_alert=True
        )


@dp.callback_query(F.data.startswith("studentchat:"))
async def start_chat_from_complaint(
    callback: CallbackQuery,
    state: FSMContext
):
    if not ADMIN_ID or callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Доступ запрещён.", show_alert=True)
        return

    try:
        student_id = int(callback.data.split(":", 1)[1])
    except ValueError:
        await callback.answer("⚠️ Неверный ID.", show_alert=True)
        return

    try:
        await bot.send_message(
            student_id,
            "💬 <b>АДМИНИСТРАТОР BAUSYNC НА СВЯЗИ!</b>\n\n"
            "Можешь отправить сообщение в ответ. ✨"
        )

        start_active_chat(student_id, "обращение")

        await state.clear()
        await state.set_state(AdminChat.chatting)
        await state.update_data(student_id=student_id)

        await callback.message.answer(
            "💬 <b>ДИАЛОГ ОТКРЫТ</b>\n\n"
            f"👤 Telegram ID: <code>{student_id}</code>\n\n"
            "✍️ Отправляй сообщения.\n"
            "🛑 Для завершения используй /stop_chat."
        )

        await callback.answer("Диалог открыт!")

    except Exception:
        logging.exception("Не удалось открыть диалог.")
        await callback.answer(
            "⚠️ Не удалось написать студенту.",
            show_alert=True
        )


@dp.message(AdminChat.chatting)
async def admin_chat_message(message: Message, state: FSMContext):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        await state.clear()
        return

    if message.text and message.text.startswith("/"):
        return

    data = await state.get_data()
    student_id = data.get("student_id")

    if not student_id:
        await state.clear()
        await message.answer("⚠️ Не найден студент для диалога.")
        return

    try:
        if message.text:
            await bot.send_message(
                int(student_id),
                "💬 <b>АДМИНИСТРАТОР:</b>\n\n" + escape(message.text)
            )

        elif message.photo:
            await bot.send_photo(
                int(student_id),
                message.photo[-1].file_id,
                caption="📷 Сообщение от администратора."
            )

        elif message.document:
            await bot.send_document(
                int(student_id),
                message.document.file_id,
                caption="📎 Документ от администратора."
            )

        else:
            await message.answer(
                "⚠️ Пока поддерживаются текст, фотографии и документы."
            )
            return

        await message.answer("✅ Сообщение отправлено студенту.")

    except Exception:
        logging.exception("Не удалось отправить сообщение студенту.")
        await message.answer("⚠️ Не удалось доставить сообщение.")


# =========================================================
# 📚 РАСПИСАНИЕ ПРЕПОДАВАТЕЛЕЙ
# =========================================================

@dp.message(F.text == "📚 Расписание преподавателей")
async def schedule_start(message: Message):
    teachers = [
        teacher for teacher in load_teachers()
        if teacher.get("name")
    ]

    if not teachers:
        await message.answer(
            "⚠️ Не удалось загрузить расписание преподавателей."
        )
        return

    buttons = []

    for index, teacher in enumerate(teachers):
        buttons.append([
            InlineKeyboardButton(
                text=f"👨‍🏫 {teacher['name'][:55]}",
                callback_data=f"schedule:{index}"
            )
        ])

    await message.answer(
        "📚 <b>РАСПИСАНИЕ ПРЕПОДАВАТЕЛЕЙ</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "Выбери преподавателя:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )


@dp.callback_query(F.data.startswith("schedule:"))
async def show_teacher_schedule(callback: CallbackQuery):
    try:
        index = int(callback.data.split(":", 1)[1])
        teachers = [
            teacher for teacher in load_teachers()
            if teacher.get("name")
        ]
        teacher = teachers[index]

    except (ValueError, IndexError):
        await callback.answer(
            "⚠️ Преподаватель не найден.",
            show_alert=True
        )
        return

    name = teacher.get("name", "Преподаватель")
    lessons = teacher.get("lessons", [])

    if not lessons:
        await callback.message.answer(
            f"📚 <b>{escape(name)}</b>\n\n"
            "ℹ️ Информация о занятиях пока отсутствует."
        )
        await callback.answer()
        return

    lines = [
        f"📚 <b>РАСПИСАНИЕ</b>",
        f"👨‍🏫 <b>{escape(name)}</b>",
        "━━━━━━━━━━━━━━━━━━",
        ""
    ]

    for lesson in lessons:
        day = escape(lesson.get("day", "День не указан"))
        time = escape(lesson.get("time", "Время не указано"))
        subject = escape(
            lesson.get("subject", "Дисциплина не указана")
        )

        lines.append(
            f"📅 <b>{day}</b>\n"
            f"🕒 {time}\n"
            f"📖 {subject}\n"
        )

    lines.append(
        "━━━━━━━━━━━━━━━━━━\n"
        "ℹ️ <i>Сверяй расписание с актуальными данными кафедры.</i>"
    )

    text = "\n".join(lines)

    # Ограничение Telegram на длину сообщения.
    if len(text) > 4000:
        text = text[:3800] + "\n\n⚠️ Список сокращён из-за ограничения Telegram."

    await callback.message.answer(text)
    await callback.answer()


# =========================================================
# ⚠️ ЖАЛОБЫ И ОБРАЩЕНИЯ
# =========================================================

@dp.message(F.text == "⚠️ Сообщить о проблеме")
async def complaint_start(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(ComplaintForm.description)

    await message.answer(
        "⚠️ <b>СООБЩЕНИЕ О ПРОБЛЕМЕ</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "💬 Опиши, что произошло.\n\n"
        "📩 Твоё обращение будет передано администратору.",
        reply_markup=ReplyKeyboardRemove()
    )


@dp.message(ComplaintForm.description)
async def complaint_finish(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("✍️ Пожалуйста, опиши проблему текстом.")
        return

    sent = await notify_admin_about_message(
        message.from_user.id,
        message.text.strip(),
        "Обращение студента"
    )

    write_log(
        "Обращение",
        "Обращение передано администратору"
        if sent else
        "Не удалось передать обращение администратору"
    )

    await state.clear()

    if sent:
        await message.answer(
            "✅ <b>ОБРАЩЕНИЕ ОТПРАВЛЕНО!</b>\n\n"
            "📩 Администратор получил твоё сообщение.\n"
            "✨ Спасибо, что помогаешь улучшать BauSync!",
            reply_markup=main_keyboard
        )
    else:
        await message.answer(
            "⚠️ <b>Не удалось отправить обращение.</b>\n\n"
            "Попробуй позже или свяжись с администратором другим способом.",
            reply_markup=main_keyboard
        )


# =========================================================
# ❓ ВОПРОСЫ И БАЗА ЗНАНИЙ
# =========================================================

@dp.message(F.text == "❓ Задать вопрос")
async def question_start(message: Message):
    await message.answer(
        "❓ <b>ЦЕНТР ПОМОЩИ BAUSYNC</b>\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "✍️ Напиши свой вопрос одним сообщением.\n\n"
        "📚 Я попробую найти ответ в базе знаний.\n"
        "💬 Если не получится, передам вопрос администратору."
    )


@dp.message(F.text)
async def answer_question(message: Message, state: FSMContext):
    # Не перехватываем сообщения, относящиеся к активному диалогу FSM.
    if await state.get_state():
        return

    text = message.text.strip()

    if text.startswith("/"):
        return

    # Если студент находится в активном диалоге,
    # передаём его сообщение администратору.
    chats = load_active_chats()
    chat = chats.get(str(message.from_user.id))

    if chat and ADMIN_ID:
        try:
            await bot.send_message(
                ADMIN_ID,
                (
                    "💬 <b>ОТВЕТ СТУДЕНТА</b>\n"
                    "━━━━━━━━━━━━━━━━━━\n\n"
                    f"🆔 <b>Заявка:</b> {escape(chat.get('request_id'))}\n"
                    f"👤 <b>Telegram ID:</b> <code>{message.from_user.id}</code>\n\n"
                    f"✉️ <b>Сообщение:</b>\n{escape(text)}"
                )
            )

            await message.answer(
                "✅ Твоё сообщение отправлено администратору."
            )

        except Exception:
            logging.exception("Не удалось передать ответ студента.")
            await message.answer(
                "⚠️ Не удалось отправить сообщение. Попробуй позже."
            )

        return

    # Проверяем рискованные просьбы до обращения к нейросети.
    lowered_text = text.casefold()
    risky = any(
        keyword.casefold() in lowered_text
        for keyword in RISKY_KEYWORDS
    )

    if risky:
        sent = await notify_admin_about_message(
            message.from_user.id,
            text,
            "Сообщение требует проверки"
        )

        write_log(
            "Безопасность",
            "Рискованная просьба остановлена до обращения к ИИ; "
            + ("администратор уведомлён" if sent
               else "уведомление администратору не доставлено")
        )

        await message.answer(
            "⚠️ Это сообщение не будет обработано нейросетью. "
            "Если вопрос связан с работой BauSync, "
            "обратись к администратору.",
            reply_markup=main_keyboard
        )
        return

    # Определяем категорию сообщения.
    category = classify(text)

    # Жалобы направляем человеку, не передавая их нейросети.
    if category == "жалоба":
        sent = await notify_admin_about_message(
            message.from_user.id,
            text,
            "Обращение студента"
        )

        write_log(
            "Обращение",
            "Сообщение классифицировано как жалоба; "
            + ("передано администратору" if sent
               else "не удалось передать администратору")
        )

        if sent:
            await message.answer(
                "📩 Твоё обращение передано администратору BauSync.",
                reply_markup=main_keyboard
            )
        else:
            await message.answer(
                "⚠️ Не удалось передать обращение. Попробуй позже.",
                reply_markup=main_keyboard
            )
        return

    # Если студент хочет записаться, направляем его к форме заявки.
    if category == "заявка":
        await message.answer(
            "📝 Чтобы оставить заявку на консультацию, "
            "нажми кнопку «Записаться на консультацию» "
            "в главном меню.",
            reply_markup=main_keyboard
        )
        return

    # Ищем ответ в базе знаний.
    try:
        answer, score = find_answer(text)
    except Exception:
        logging.exception("Ошибка поиска ответа в базе знаний.")
        answer, score = None, 0

    if answer and score >= 2:
        await message.answer(
            "🎓 <b>ОТВЕТ BAUSYNC</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"{answer}\n\n"
            "✨ Надеюсь, информация помогла!",
            reply_markup=main_keyboard
        )
        return

    # Если FAQ не помог, пробуем локальную нейросеть Ollama.
    ai_answer = await ask_ai(text, FAQ)

    if ai_answer:
        await message.answer(
            "🤖 <b>ОТВЕТ BAUSYNC</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"{escape(ai_answer)}\n\n"
            "✨ Если ответ не помог, обратись к администратору.",
            reply_markup=main_keyboard
        )
        return

    # Если нейросеть недоступна — передаём вопрос человеку.
    write_log(
        "AI fallback",
        "Ollama недоступна или не вернула ответ; вопрос передан администратору"
    )

    sent = await notify_admin_about_message(
        message.from_user.id,
        text,
        "Вопрос студента"
    )

    if sent:
        await message.answer(
            "🔔 <b>ВОПРОС ПЕРЕДАН АДМИНИСТРАТОРУ</b>\n\n"
            "📩 Сейчас я не смог подготовить ответ. "
            "Администратор получил твоё сообщение.\n\n"
            "✨ Спасибо за обращение!",
            reply_markup=main_keyboard
        )
    else:
        await message.answer(
            "⚠️ <b>Не удалось передать вопрос.</b>\n\n"
            "Попробуй позже.",
            reply_markup=main_keyboard
        )


# =========================================================
# 📊 ОТЧЁТ ДЛЯ АДМИНИСТРАТОРА
# =========================================================

@dp.message(Command("report"))
async def report_command(message: Message):
    if not ADMIN_ID or message.from_user.id != ADMIN_ID:
        await message.answer(
            "⛔ Эта команда доступна только администратору."
        )
        return

    from collections import Counter
    from logger import LOG_FILE
    from verify_log import verify

    try:
        if not os.path.exists(LOG_FILE):
            await message.answer("📊 Журнал событий пока пуст.")
            return

        categories = Counter()
        results = Counter()
        total = 0
        damaged = 0

        with open(LOG_FILE, "r", encoding="utf-8") as file:
            for line in file:
                if not line.strip():
                    continue

                try:
                    event = json.loads(line)

                    if not isinstance(event, dict):
                        damaged += 1
                        continue

                    categories[str(event.get("category", "Не указана"))] += 1
                    results[str(event.get("result", "Не указан"))] += 1
                    total += 1

                except (json.JSONDecodeError, ValueError):
                    damaged += 1

        # Проверяем не только количество событий, но и SHA-256 цепочку.
        chain_valid = verify()

        if chain_valid:
            integrity_text = "Подтверждена"
        else:
            integrity_text = "НАРУШЕНА"

        category_text = "\n".join(
            f"• {html.escape(name)}: {count}"
            for name, count in categories.most_common()
        ) or "Нет данных"

        result_text = "\n".join(
            f"• {html.escape(name)}: {count}"
            for name, count in results.most_common()
        ) or "Нет данных"

        await message.answer(
            "📊 <b>ОТЧЁТ BAUSYNC</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"📋 <b>Всего событий:</b> {total}\n"
            f"⚠️ <b>Повреждённых строк:</b> {damaged}\n"
            f"🔐 <b>Целостность SHA-256:</b> {integrity_text}\n\n"
            "<b>События по категориям:</b>\n"
            f"{category_text}\n\n"
            "<b>Результаты событий:</b>\n"
            f"{result_text}\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "<i>Данные получены из журнала событий.</i>"
        )

    except Exception:
        logging.exception("Ошибка формирования отчёта.")

        await message.answer(
            "⚠️ Не удалось сформировать отчёт."
        )


# 🚀 ЗАПУСК BAUSYNC
# =========================================================

async def main():
    logging.info("🎓 Запуск BauSync...")

    if not ADMIN_ID:
        logging.warning(
            "⚠️ ADMIN_ID не задан. "
            "Уведомления администратору работать не будут."
        )

    await bot.delete_webhook(drop_pending_updates=True)

    try:
        logging.info("🚀 BauSync запущен. Ожидаю сообщения...")
        await dp.start_polling(bot)

    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        logging.info("🛑 BauSync остановлен пользователем.")

    except Exception:
        logging.exception("❌ Критическая ошибка при запуске BauSync.")
