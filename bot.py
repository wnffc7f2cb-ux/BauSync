import asyncio
import os
import json
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardRemove,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery
)

from requests import (
    ConsultationRequest, save_request, load_requests,
    get_request_by_id, update_request_status,
    update_request_proposal, accept_proposal, update_request_comment
)
from logger import write_log
from knowledge_base import classify, find_answer
from config import ADMIN_ID

BOT_TOKEN = os.getenv("BOT_TOKEN")

if not BOT_TOKEN:
    raise ValueError("Не найден токен Telegram-бота")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# ==========================================
# 🎨 ЧИСТЫЙ ДИЗАЙН (без рамок!)
# ==========================================
BRAND = "🦉 <b>BauSync</b> · <i>МГТУ им. Баумана</i>"
LINE = "─────────────────────────"


def step_header(step, total, title):
    """Красивый заголовок шага"""
    return f"📝 <b>{title}</b>\nШаг <b>{step} из {total}</b>\n{LINE}"


# ==========================================
# 1. ЗАГРУЗКА РАСПИСАНИЯ
# ==========================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
JSON_PATH = os.path.join(BASE_DIR, "teachers.json")


def load_teachers():
    try:
        with open(JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            teachers_list = data.get("teachers", [])
            print(f"✅ База расписания загружена! ({len(teachers_list)} преподавателей)")
            return teachers_list
    except Exception as e:
        print(f"Ошибка загрузки: {e}")
        return []


teachers_db = load_teachers()


# ==========================================
# 2. АНАЛИЗ РАСПИСАНИЯ
# ==========================================
def get_teacher_by_name(name):
    name_lower = name.lower()
    for t in teachers_db:
        teacher_name_lower = t["name"].lower()
        if teacher_name_lower == name_lower or teacher_name_lower.startswith(name_lower):
            return t
    return None


def get_teacher_available_days(teacher_name):
    teacher = get_teacher_by_name(teacher_name)
    if not teacher:
        return []

    days = set()
    for lesson in teacher["lessons"]:
        days.add(lesson["day"])

    day_order = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
    return [day for day in day_order if day in days]


def get_teacher_free_slots(teacher_name, day_of_week):
    teacher = get_teacher_by_name(teacher_name)
    if not teacher:
        return []

    busy_slots = []
    for lesson in teacher["lessons"]:
        if lesson["day"] == day_of_week:
            time_range = lesson["time"]
            if "–" in time_range:
                start_str, end_str = time_range.split("–")
            elif "-" in time_range:
                start_str, end_str = time_range.split("-")
            else:
                continue

            try:
                start_h, start_m = map(int, start_str.strip().split(":"))
                end_h, end_m = map(int, end_str.strip().split(":"))
                busy_slots.append((start_h * 60 + start_m, end_h * 60 + end_m))
            except ValueError:
                continue

    busy_slots.sort()
    free_slots = []

    for hour in range(9, 20):
        for minute in [0, 30]:
            slot_start = hour * 60 + minute
            slot_end = slot_start + 90

            is_free = True
            for busy_start, busy_end in busy_slots:
                if not (slot_end <= busy_start or slot_start >= busy_end):
                    is_free = False
                    break

            if is_free:
                free_slots.append(f"{hour:02d}:{minute:02d}")

    return free_slots[:10]


# ==========================================
# 3. СОСТОЯНИЯ И КЛАВИАТУРЫ
# ==========================================
class RequestForm(StatesGroup):
    student = State()
    group = State()
    teacher = State()
    subject = State()
    participants = State()
    format_type = State()
    day_of_week = State()
    time = State()


class ReportProblem(StatesGroup):
    waiting_for_description = State()


class ModeratorChat(StatesGroup):
    chatting_with_user = State()


class TeacherProposal(StatesGroup):
    waiting_for_day = State()
    waiting_for_time = State()
    waiting_for_comment = State()


class TeacherApproval(StatesGroup):
    waiting_for_comment = State()


class TeacherRejection(StatesGroup):
    waiting_for_reason = State()


main_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="📝 Оставить заявку"),
            KeyboardButton(text="📅 Расписание")
        ],
        [
            KeyboardButton(text="❓ Вопрос"),
            KeyboardButton(text="⚠️ Проблема")
        ]
    ],
    resize_keyboard=True
)

format_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="🏛 Очно"),
            KeyboardButton(text="💻 Онлайн")
        ],
        [KeyboardButton(text="❌ Отмена")]
    ],
    resize_keyboard=True
)


# ==========================================
# 4. ОБРАБОТЧИКИ КОМАНД
# ==========================================
@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()

    welcome_text = (
        f"🦉 <b>BauSync</b>\n"
        f"<i>ИИ-ассистент МГТУ им. Баумана</i>\n\n"
        f"👋 <b>Здравствуйте, {message.from_user.first_name}!</b>\n\n"
        f"Я помогу организовать групповую консультацию с преподавателем.\n\n"
        f"<b>Что я умею:</b>\n"
        f"📝 Создавать заявки на консультации\n"
        f"📅 Показывать расписание преподавателей\n"
        f"❓ Отвечать на частые вопросы\n"
        f"⚠️ Передавать жалобы модератору\n\n"
        f"👇 <b>Выберите действие в меню ниже</b>"
    )

    await message.answer(
        welcome_text,
        parse_mode="HTML",
        reply_markup=main_keyboard
    )
    write_log("Система", f"Пользователь {message.from_user.id} начал работу")


@dp.message(Command("cancel"))
async def cancel_command(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "❌ <b>Операция отменена</b>\n\nВозвращаю в главное меню.",
        parse_mode="HTML",
        reply_markup=main_keyboard
    )


@dp.message(F.text == "❌ Отмена")
async def cancel_request(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "❌ <b>Операция отменена</b>\n\nВозвращаю в главное меню.",
        parse_mode="HTML",
        reply_markup=main_keyboard
    )


# ==========================================
# 5. СОЗДАНИЕ ЗАЯВКИ (FSM)
# ==========================================
@dp.message(F.text == "📝 Оставить заявку")
async def create_request_start(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(RequestForm.student)
    await state.update_data(student_telegram_id=message.from_user.id)

    await message.answer(
        step_header(1, 8, "Создание заявки") + "\n\n"
                                               "👤 <b>Напишите ваше имя и фамилию</b>\n\n"
                                               "<i>Например: Иван Петров</i>",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardRemove()
    )


@dp.message(RequestForm.student)
async def get_student(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("⚠️ Пожалуйста, напишите ваше имя.", parse_mode="HTML")
        return

    await state.update_data(student=message.text.strip())
    await state.set_state(RequestForm.group)

    await message.answer(
        step_header(2, 8, "Создание заявки") + "\n\n"
                                               "🎓 <b>Напишите номер вашей группы</b>\n\n"
                                               "<i>Например: М5М6-31М</i>",
        parse_mode="HTML"
    )


@dp.message(RequestForm.group)
async def get_group(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("⚠️ Напишите номер группы.", parse_mode="HTML")
        return

    await state.update_data(group=message.text.strip())
    await state.set_state(RequestForm.teacher)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[])
    for index, t in enumerate(teachers_db):
        prefix = "🧪 " if t.get("is_test_teacher") else "👨‍🏫 "
        keyboard.inline_keyboard.append([
            InlineKeyboardButton(text=f"{prefix}{t['name']}", callback_data=f"select_teacher_{index}")
        ])

    await message.answer(
        step_header(3, 8, "Создание заявки") + "\n\n"
                                               "👨‍🏫 <b>Выберите преподавателя из списка</b>\n\n"
                                               "<i>🧪 — тестовый преподаватель</i>",
        parse_mode="HTML",
        reply_markup=keyboard
    )


@dp.callback_query(F.data.startswith("select_teacher_"), RequestForm.teacher)
async def process_teacher_selection(callback: CallbackQuery, state: FSMContext):
    teacher_index = int(callback.data.replace("select_teacher_", ""))
    teacher = teachers_db[teacher_index]

    await state.update_data(teacher=teacher["name"])
    await state.set_state(RequestForm.subject)

    await callback.message.edit_text(
        f"✅ <b>Преподаватель выбран:</b> {teacher['name']}\n\n"
        + step_header(4, 8, "Создание заявки") + "\n\n"
                                                 "📚 <b>По какой дисциплине нужна консультация?</b>",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.message(RequestForm.subject)
async def get_subject(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("⚠️ Укажите дисциплину.", parse_mode="HTML")
        return

    await state.update_data(subject=message.text.strip())
    await state.set_state(RequestForm.participants)

    await message.answer(
        step_header(5, 8, "Создание заявки") + "\n\n"
                                               "👥 <b>Сколько человек планирует прийти?</b>\n\n"
                                               "<i>Введите число (например: 15)</i>",
        parse_mode="HTML"
    )


@dp.message(RequestForm.participants)
async def get_participants(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("⚠️ Введите число.", parse_mode="HTML")
        return

    try:
        participants = int(message.text.strip())
        if participants <= 0:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ Введите положительное число.", parse_mode="HTML")
        return

    await state.update_data(participants=participants)
    await state.set_state(RequestForm.format_type)

    await message.answer(
        step_header(6, 8, "Создание заявки") + "\n\n"
                                               "🏛 <b>Выберите формат консультации</b>\n\n"
                                               "🏛 <b>Очно</b> — в аудитории МГТУ\n"
                                               "💻 <b>Онлайн</b> — через видеосвязь",
        parse_mode="HTML",
        reply_markup=format_keyboard
    )


@dp.message(RequestForm.format_type)
async def get_format(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("⚠️ Выберите формат.", parse_mode="HTML")
        return

    format_type = message.text.strip().lower()
    if "очно" in format_type:
        format_type = "очно"
    elif "онлайн" in format_type:
        format_type = "онлайн"
    else:
        await message.answer("⚠️ Выберите «🏛 Очно» или «💻 Онлайн».", parse_mode="HTML")
        return

    await state.update_data(format_type=format_type)

    data = await state.get_data()
    teacher_name = data.get("teacher")
    available_days = get_teacher_available_days(teacher_name)

    if not available_days:
        await message.answer(
            "❌ <b>Ошибка</b>\n\nУ преподавателя нет занятий в расписании.",
            parse_mode="HTML",
            reply_markup=main_keyboard
        )
        await state.clear()
        return

    await state.set_state(RequestForm.day_of_week)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[])
    for day in available_days:
        keyboard.inline_keyboard.append([
            InlineKeyboardButton(text=f"📅 {day}", callback_data=f"select_day_{day}")
        ])

    await message.answer(
        step_header(7, 8, "Создание заявки") + "\n\n"
                                               "📅 <b>Выберите удобный день</b>",
        parse_mode="HTML",
        reply_markup=keyboard
    )


@dp.callback_query(F.data.startswith("select_day_"), RequestForm.day_of_week)
async def process_day_selection(callback: CallbackQuery, state: FSMContext):
    day = callback.data.replace("select_day_", "")
    await state.update_data(day_of_week=day)

    data = await state.get_data()
    teacher_name = data.get("teacher")
    free_slots = get_teacher_free_slots(teacher_name, day)

    if not free_slots:
        await callback.message.edit_text(
            f"⚠️ <b>Нет свободных слотов</b>\n\nНа <b>{day}</b> нет доступного времени.\nПопробуйте другой день.",
            parse_mode="HTML"
        )
        await callback.answer()
        return

    await state.set_state(RequestForm.time)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[])
    for slot in free_slots:
        keyboard.inline_keyboard.append([
            InlineKeyboardButton(text=f"⏰ {slot}", callback_data=f"select_time_{slot}")
        ])

    await callback.message.edit_text(
        step_header(8, 8, "Создание заявки") + "\n\n"
                                               f"📅 День: <b>{day}</b>\n\n"
                                               "⏰ <b>Выберите удобное время</b>",
        parse_mode="HTML",
        reply_markup=keyboard
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("select_time_"), RequestForm.time)
async def process_time_selection(callback: CallbackQuery, state: FSMContext):
    time_str = callback.data.replace("select_time_", "")
    await state.update_data(time=time_str)
    await callback.answer()
    await finalize_request(callback.message, state)


@dp.message(RequestForm.time)
async def get_time(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("⚠️ Укажите время.", parse_mode="HTML")
        return

    await state.update_data(time=message.text.strip())
    await finalize_request(message, state)


async def finalize_request(message: Message, state: FSMContext):
    """Завершает создание заявки"""
    data = await state.get_data()

    request = ConsultationRequest(
        student=data["student"],
        group=data["group"],
        teacher=data["teacher"],
        subject=data["subject"],
        participants=data["participants"],
        format_type=data["format_type"],
        date=data["day_of_week"],
        time=data["time"]
    )
    request.student_telegram_id = data.get("student_telegram_id")

    if save_request(request):
        write_log("Заявка", f"Создана заявка {request.request_id}")

        teacher_data = get_teacher_by_name(request.teacher)
        teacher_notified = False

        if teacher_data and teacher_data.get("telegram_id"):
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text="✅ Одобрить", callback_data=f"appr_{request.request_id}"),
                    InlineKeyboardButton(text="❌ Отклонить", callback_data=f"rej_{request.request_id}")
                ],
                [
                    InlineKeyboardButton(text="🔄 Другое время", callback_data=f"prop_{request.request_id}")
                ]
            ])

            try:
                is_test = teacher_data.get("is_test_teacher", False)
                test_mark = "🧪 " if is_test else ""

                teacher_message = (
                    f"{test_mark}📬 <b>Новая заявка на консультацию</b>\n\n"
                    f"🎫 Номер: <code>{request.request_id}</code>\n"
                    f"👤 Студент: {request.student}\n"
                    f"🎓 Группа: {request.group}\n"
                    f"📚 Дисциплина: {request.subject}\n"
                    f"👥 Участников: {request.participants}\n"
                    f"🏛 Формат: {request.format_type}\n"
                    f"📅 День: {request.date}\n"
                    f"⏰ Время: {request.time}\n\n"
                    f"👇 <b>Выберите действие</b>"
                )

                await bot.send_message(
                    teacher_data["telegram_id"],
                    teacher_message,
                    parse_mode="HTML",
                    reply_markup=keyboard
                )
                teacher_notified = True
                write_log("Заявка", f"Отправлена преподавателю {request.teacher}")
            except Exception as e:
                print(f"Ошибка отправки преподавателю: {e}")

        if not teacher_notified and ADMIN_ID:
            try:
                await bot.send_message(
                    ADMIN_ID,
                    f"📬 <b>Заявка без преподавателя</b>\n\n"
                    f"🎫 <code>{request.request_id}</code>\n"
                    f"👨‍🏫 {request.teacher}\n"
                    f"📅 {request.date}, ⏰ {request.time}",
                    parse_mode="HTML"
                )
            except Exception as e:
                print(f"Ошибка: {e}")

        status_message = "📨 Заявка отправлена преподавателю.\nОжидайте решения." if teacher_notified else "⚠️ Передано администратору."

        success_text = (
            f"✅ <b>Заявка создана!</b>\n\n"
            f"🎫 Номер: <code>{request.request_id}</code>\n"
            f"{LINE}\n"
            f"👤 Студент: {request.student}\n"
            f"🎓 Группа: {request.group}\n"
            f"👨‍🏫 Преподаватель: {request.teacher}\n"
            f"📚 Дисциплина: {request.subject}\n"
            f"👥 Участников: {request.participants}\n"
            f"🏛 Формат: {request.format_type}\n"
            f"📅 День: {request.date}\n"
            f"⏰ Время: {request.time}\n"
            f"{LINE}\n"
            f"<i>{status_message}</i>"
        )

        await message.answer(
            success_text,
            parse_mode="HTML",
            reply_markup=main_keyboard
        )
    else:
        await message.answer(
            "❌ <b>Ошибка сохранения</b>\n\nНе удалось сохранить заявку. Попробуйте позже.",
            parse_mode="HTML",
            reply_markup=main_keyboard
        )
    await state.clear()


# ==========================================
# 6. РЕШЕНИЯ ПРЕПОДАВАТЕЛЯ
# ==========================================
@dp.callback_query(F.data.startswith("appr_"))
async def approve_start(callback: CallbackQuery, state: FSMContext):
    request_id = callback.data.replace("appr_", "")

    await state.set_state(TeacherApproval.waiting_for_comment)
    await state.update_data(approval_request_id=request_id)

    await callback.message.answer(
        f"✅ <b>Одобрение заявки</b> <code>{request_id}</code>\n\n"
        f"💬 <b>Добавьте комментарий для студентов</b>\n\n"
        f"<i>Например:</i>\n"
        f"• Аудитория 526К\n"
        f"• Возьмите с собой ноутбук\n"
        f"• Разберём темы 1-3\n\n"
        f"Чтобы одобрить без комментария, напишите: <code>-</code>",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.message(TeacherApproval.waiting_for_comment)
async def approve_with_comment(message: Message, state: FSMContext):
    data = await state.get_data()
    request_id = data.get("approval_request_id")

    comment = message.text.strip()
    if comment == "-":
        comment = None
    else:
        update_request_comment(request_id, comment)

    if update_request_status(request_id, "Одобрено"):
        request = get_request_by_id(request_id)

        if request and request.get("student_telegram_id"):
            comment_text = f"\n\n💬 <b>Комментарий преподавателя:</b>\n<i>{comment}</i>" if comment else ""

            student_message = (
                f"🎉 <b>Ваша заявка одобрена!</b>\n\n"
                f"🎫 Номер: <code>{request_id}</code>\n"
                f"👨‍🏫 Преподаватель: {request['teacher']}\n"
                f"📅 День: <b>{request['date']}</b>\n"
                f"⏰ Время: <b>{request['time']}</b>"
                f"{comment_text}\n\n"
                f"Консультация состоится в указанное время."
            )

            try:
                await bot.send_message(
                    request["student_telegram_id"],
                    student_message,
                    parse_mode="HTML"
                )
            except Exception as e:
                print(f"Ошибка: {e}")

        comment_note = f"\n💬 Комментарий: <i>{comment}</i>" if comment else ""

        await message.answer(
            f"✅ <b>Заявка одобрена</b> <code>{request_id}</code>{comment_note}\n\nСтудент уведомлён.",
            parse_mode="HTML"
        )

        write_log("Заявка", f"Одобрена {request_id}")

    await state.clear()


@dp.callback_query(F.data.startswith("rej_"))
async def reject_start(callback: CallbackQuery, state: FSMContext):
    request_id = callback.data.replace("rej_", "")

    await state.set_state(TeacherRejection.waiting_for_reason)
    await state.update_data(rejection_request_id=request_id)

    await callback.message.answer(
        f"❌ <b>Отклонение заявки</b> <code>{request_id}</code>\n\n"
        f"💬 <b>Укажите причину отклонения</b>\n\n"
        f"<i>Например:</i>\n"
        f"• В это время уже запланирована другая консультация\n"
        f"• Недостаточно участников\n\n"
        f"Чтобы отклонить без причины, напишите: <code>-</code>",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.message(TeacherRejection.waiting_for_reason)
async def reject_with_reason(message: Message, state: FSMContext):
    data = await state.get_data()
    request_id = data.get("rejection_request_id")

    reason = message.text.strip()
    if reason == "-":
        reason = None
    else:
        update_request_comment(request_id, reason)

    if update_request_status(request_id, "Отклонено"):
        request = get_request_by_id(request_id)

        if request and request.get("student_telegram_id"):
            reason_text = f"\n\n💬 <b>Причина отклонения:</b>\n<i>{reason}</i>" if reason else ""

            student_message = (
                f"❌ <b>Ваша заявка отклонена</b>\n\n"
                f"🎫 Номер: <code>{request_id}</code>\n"
                f"👨‍🏫 Преподаватель: {request['teacher']}"
                f"{reason_text}\n\n"
                f"Вы можете создать новую заявку с другим временем."
            )

            try:
                await bot.send_message(
                    request["student_telegram_id"],
                    student_message,
                    parse_mode="HTML"
                )
            except Exception as e:
                print(f"Ошибка: {e}")

        reason_note = f"\n💬 Причина: <i>{reason}</i>" if reason else ""

        await message.answer(
            f"❌ <b>Заявка отклонена</b> <code>{request_id}</code>{reason_note}\n\nСтудент уведомлён.",
            parse_mode="HTML"
        )

        write_log("Заявка", f"Отклонена {request_id}")

    await state.clear()


# ==========================================
# 7. ПРЕДЛОЖЕНИЕ ДРУГОГО ВРЕМЕНИ
# ==========================================
@dp.callback_query(F.data.startswith("prop_"))
async def propose_start(callback: CallbackQuery, state: FSMContext):
    request_id = callback.data.replace("prop_", "")
    request = get_request_by_id(request_id)

    if not request:
        await callback.answer("Заявка не найдена")
        return

    await state.set_state(TeacherProposal.waiting_for_day)
    await state.update_data(
        proposal_request_id=request_id,
        teacher_name=request["teacher"]
    )

    available_days = get_teacher_available_days(request["teacher"])

    if not available_days:
        await callback.message.answer(
            "❌ <b>Ошибка</b>\n\nУ преподавателя нет занятий в расписании.",
            parse_mode="HTML"
        )
        await callback.answer()
        await state.clear()
        return

    keyboard = InlineKeyboardMarkup(inline_keyboard=[])
    for day in available_days:
        keyboard.inline_keyboard.append([
            InlineKeyboardButton(text=f"📅 {day}", callback_data=f"pday_{request_id}_{day}")
        ])

    keyboard.inline_keyboard.append([
        InlineKeyboardButton(text="⌨️ Ввести день вручную", callback_data="pday_manual")
    ])

    keyboard.inline_keyboard.append([
        InlineKeyboardButton(text="❌ Отмена", callback_data=f"pcancel_{request_id}")
    ])

    await callback.message.answer(
        f"🔄 <b>Предложение нового времени</b>\n"
        f"Заявка: <code>{request_id}</code>\n\n"
        f"<b>Шаг 1 из 3</b> · Выбор дня\n\n"
        f"📅 <b>Выберите день недели</b>",
        parse_mode="HTML",
        reply_markup=keyboard
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("pcancel_"))
async def cancel_proposal(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    try:
        await callback.message.edit_text("❌ <b>Предложение отменено</b>", parse_mode="HTML")
    except:
        pass
    await callback.answer("Отменено")


@dp.callback_query(F.data == "pday_manual", TeacherProposal.waiting_for_day)
async def propose_day_manual_start(callback: CallbackQuery, state: FSMContext):
    await state.update_data(manual_day=True)
    await callback.message.answer(
        "⌨️ <b>Введите день вручную</b>\n\n<i>Например: Понедельник, 25 декабря</i>",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("pday_"), TeacherProposal.waiting_for_day)
async def propose_day_select(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.replace("pday_", "").split("_", 1)
    request_id = parts[0]
    day = parts[1]

    await state.update_data(proposed_day=day, manual_day=False)
    await state.set_state(TeacherProposal.waiting_for_time)

    data = await state.get_data()
    teacher_name = data.get("teacher_name")
    free_slots = get_teacher_free_slots(teacher_name, day)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[])

    if free_slots:
        for slot in free_slots:
            keyboard.inline_keyboard.append([
                InlineKeyboardButton(text=f"⏰ {slot}", callback_data=f"ptime_{request_id}_{slot}")
            ])

    keyboard.inline_keyboard.append([
        InlineKeyboardButton(text="⌨️ Ввести время вручную", callback_data="ptime_manual")
    ])

    keyboard.inline_keyboard.append([
        InlineKeyboardButton(text="❌ Отмена", callback_data="pcancel_final")
    ])

    slots_note = f"\n\n<i>Найдено {len(free_slots)} свободных слотов</i>" if free_slots else "\n\n<i>Свободных слотов нет — введите время вручную</i>"

    await callback.message.edit_text(
        f"🔄 <b>Предложение нового времени</b>\n\n"
        f"📅 День: <b>{day}</b>\n\n"
        f"<b>Шаг 2 из 3</b> · Выбор времени{slots_note}",
        parse_mode="HTML",
        reply_markup=keyboard
    )
    await callback.answer()


@dp.message(TeacherProposal.waiting_for_day)
async def propose_day_manual_input(message: Message, state: FSMContext):
    data = await state.get_data()
    if not data.get("manual_day"):
        return

    day = message.text.strip()
    await state.update_data(proposed_day=day)
    await state.set_state(TeacherProposal.waiting_for_time)

    await message.answer(
        f"📅 День: <b>{day}</b>\n\n"
        f"<b>Шаг 2 из 3</b> · Ввод времени\n\n"
        f"<i>Например: 14:30</i>",
        parse_mode="HTML"
    )


@dp.callback_query(F.data == "ptime_manual", TeacherProposal.waiting_for_time)
async def propose_time_manual_start(callback: CallbackQuery, state: FSMContext):
    await state.update_data(manual_time=True)
    await callback.message.answer(
        "⌨️ <b>Введите время вручную</b>\n\n<i>Например: 14:30</i>",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("ptime_"), TeacherProposal.waiting_for_time)
async def propose_time_select(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.replace("ptime_", "").split("_", 1)
    request_id = parts[0]
    time_str = parts[1]

    await state.update_data(proposed_time=time_str, manual_time=False)
    await state.set_state(TeacherProposal.waiting_for_comment)

    data = await state.get_data()
    proposed_day = data.get("proposed_day")

    await callback.message.edit_text(
        f"🔄 <b>Предложение нового времени</b>\n\n"
        f"📅 День: <b>{proposed_day}</b>\n"
        f"⏰ Время: <b>{time_str}</b>\n\n"
        f"<b>Шаг 3 из 3</b> · Комментарий\n\n"
        f"💬 <b>Добавьте комментарий для студента</b>\n\n"
        f"<i>Например:</i>\n"
        f"• Аудитория 526К\n"
        f"• Возьмите с собой ноутбук\n\n"
        f"Чтобы пропустить: <code>-</code>",
        parse_mode="HTML"
    )
    await callback.answer()


@dp.message(TeacherProposal.waiting_for_time)
async def propose_time_manual_input(message: Message, state: FSMContext):
    data = await state.get_data()
    if not data.get("manual_time"):
        return

    time_str = message.text.strip()
    await state.update_data(proposed_time=time_str)
    await state.set_state(TeacherProposal.waiting_for_comment)

    proposed_day = data.get("proposed_day")

    await message.answer(
        f"📅 День: <b>{proposed_day}</b>\n"
        f"⏰ Время: <b>{time_str}</b>\n\n"
        f"<b>Шаг 3 из 3</b> · Комментарий\n\n"
        f"💬 <b>Добавьте комментарий для студента</b>\n\n"
        f"Чтобы пропустить: <code>-</code>",
        parse_mode="HTML"
    )


@dp.message(TeacherProposal.waiting_for_comment)
async def propose_comment_input(message: Message, state: FSMContext):
    data = await state.get_data()
    request_id = data.get("proposal_request_id")
    proposed_day = data.get("proposed_day")
    proposed_time = data.get("proposed_time")

    comment = message.text.strip()
    if comment == "-":
        comment = None

    if update_request_proposal(request_id, proposed_day, proposed_time, comment):
        request = get_request_by_id(request_id)

        if request and request.get("student_telegram_id"):
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="✅ Принять предложение",
                        callback_data=f"accept_prop_{request_id}"
                    ),
                    InlineKeyboardButton(
                        text="❌ Отклонить",
                        callback_data=f"reject_prop_{request_id}"
                    )
                ]
            ])

            comment_text = f"\n\n💬 <b>Комментарий преподавателя:</b>\n<i>{comment}</i>" if comment else ""

            student_message = (
                f"🔄 <b>Преподаватель предложил другое время!</b>\n\n"
                f"🎫 Заявка: <code>{request_id}</code>\n"
                f"👨‍🏫 Преподаватель: {request['teacher']}\n\n"
                f"<b>Вы предложили:</b>\n"
                f"📅 {request['date']}, ⏰ {request['time']}\n\n"
                f"<b>Преподаватель предлагает:</b>\n"
                f"📅 <b>{proposed_day}</b>, ⏰ <b>{proposed_time}</b>"
                f"{comment_text}\n\n"
                f"👇 <b>Принять предложение?</b>"
            )

            try:
                await bot.send_message(
                    request["student_telegram_id"],
                    student_message,
                    parse_mode="HTML",
                    reply_markup=keyboard
                )
            except Exception as e:
                print(f"Ошибка отправки студенту: {e}")

        comment_note = f"\n💬 Комментарий: <i>{comment}</i>" if comment else ""

        await message.answer(
            f"✅ <b>Предложение отправлено студенту!</b>\n\n"
            f"🎫 Заявка: <code>{request_id}</code>\n"
            f"📅 {proposed_day}, ⏰ {proposed_time}{comment_note}",
            parse_mode="HTML"
        )

        write_log("Заявка", f"Предложено новое время для {request_id}")

    await state.clear()


@dp.callback_query(F.data == "pcancel_final")
async def cancel_proposal_final(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    try:
        await callback.message.edit_text("❌ <b>Предложение отменено</b>", parse_mode="HTML")
    except:
        pass
    await callback.answer("Отменено")


# ==========================================
# 8. РЕШЕНИЕ СТУДЕНТА ПО ПРЕДЛОЖЕНИЮ
# ==========================================
@dp.callback_query(F.data.startswith("accept_prop_"))
async def accept_proposal_handler(callback: CallbackQuery):
    request_id = callback.data.replace("accept_prop_", "")

    if accept_proposal(request_id):
        request = get_request_by_id(request_id)

        comment_text = f"\n\n💬 <b>Комментарий:</b>\n<i>{request['teacher_comment']}</i>" if request.get(
            "teacher_comment") else ""

        await callback.message.edit_text(
            f"✅ <b>Предложение принято!</b>\n\n"
            f"🎫 Заявка: <code>{request_id}</code>\n"
            f"👨‍🏫 Преподаватель: {request['teacher']}\n"
            f"📅 <b>Новое время:</b> {request['date']}, ⏰ {request['time']}{comment_text}\n\n"
            f"Консультация состоится в это время.",
            parse_mode="HTML"
        )

        teacher_data = get_teacher_by_name(request["teacher"])
        if teacher_data and teacher_data.get("telegram_id"):
            try:
                await bot.send_message(
                    teacher_data["telegram_id"],
                    f"✅ <b>Студент принял ваше предложение!</b>\n\n"
                    f"🎫 Заявка: <code>{request_id}</code>\n"
                    f"👤 Студент: {request['student']}\n"
                    f"📅 {request['date']}, ⏰ {request['time']}",
                    parse_mode="HTML"
                )
            except Exception as e:
                print(f"Ошибка: {e}")

        write_log("Заявка", f"Студент принял предложение {request_id}")

    await callback.answer("Предложение принято")


@dp.callback_query(F.data.startswith("reject_prop_"))
async def reject_proposal_handler(callback: CallbackQuery):
    request_id = callback.data.replace("reject_prop_", "")

    if update_request_status(request_id, "Ожидает согласования"):
        request = get_request_by_id(request_id)

        await callback.message.edit_text(
            f"❌ <b>Предложение отклонено</b>\n\n"
            f"🎫 Заявка: <code>{request_id}</code>\n\n"
            f"Вы можете создать новую заявку с другим временем.",
            parse_mode="HTML"
        )

        teacher_data = get_teacher_by_name(request["teacher"])
        if teacher_data and teacher_data.get("telegram_id"):
            try:
                await bot.send_message(
                    teacher_data["telegram_id"],
                    f"❌ <b>Студент отклонил ваше предложение</b>\n\n"
                    f"🎫 Заявка: <code>{request_id}</code>\n"
                    f"👤 Студент: {request['student']}\n\n"
                    f"Статус возвращён в 'Ожидает согласования'.",
                    parse_mode="HTML"
                )
            except Exception as e:
                print(f"Ошибка: {e}")

        write_log("Заявка", f"Студент отклонил предложение {request_id}")

    await callback.answer("Предложение отклонено")


# ==========================================
# 9. ПРОСМОТР РАСПИСАНИЯ
# ==========================================
@dp.message(F.text == "📅 Расписание")
async def show_schedule(message: Message):
    if not teachers_db:
        await message.answer(
            "⚠️ <b>База расписания пуста</b>\n\nПроверьте файл teachers.json",
            parse_mode="HTML",
            reply_markup=main_keyboard
        )
        return

    keyboard = InlineKeyboardMarkup(inline_keyboard=[])
    for index, t in enumerate(teachers_db):
        prefix = "🧪 " if t.get("is_test_teacher") else "👨‍🏫 "
        keyboard.inline_keyboard.append([
            InlineKeyboardButton(text=f"{prefix}{t['name']}", callback_data=f"schedule_{index}")
        ])

    await message.answer(
        "📅 <b>Расписание преподавателей</b>\n\n👨‍🏫 <b>Выберите преподавателя:</b>",
        parse_mode="HTML",
        reply_markup=keyboard
    )


@dp.callback_query(F.data.startswith("schedule_"))
async def process_schedule_callback(callback: CallbackQuery):
    try:
        teacher_index = int(callback.data.replace("schedule_", ""))
        found_teacher = teachers_db[teacher_index]
    except (ValueError, IndexError):
        await callback.message.answer("❌ <b>Преподаватель не найден</b>", parse_mode="HTML")
        await callback.answer()
        return

    test_mark = " 🧪 <i>(тестовый)</i>" if found_teacher.get("is_test_teacher") else ""

    schedule_details = ""
    for lesson in found_teacher["lessons"]:
        schedule_details += (
            f"\n🔵 <b>{lesson['day']}</b> · ⏰ {lesson['time']}\n"
            f"   📚 {lesson['subject']}\n"
            f"   👥 {lesson['group']} · 🏛 Ауд. {lesson['audience']}\n"
        )

    await callback.message.answer(
        f"📅 <b>Расписание</b>\n👤 <i>{found_teacher['name']}</i>{test_mark}\n{schedule_details}",
        parse_mode="HTML"
    )
    await callback.answer()


# ==========================================
# 10. ЖАЛОБЫ И МОДЕРАЦИЯ
# ==========================================
@dp.message(F.text == "❓ Вопрос")
async def ask_question(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "💬 <b>Задайте вопрос одним сообщением</b>\n\nЯ попробую найти ответ в базе знаний.",
        parse_mode="HTML"
    )


@dp.message(F.text == "⚠️ Проблема")
async def report_problem(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(ReportProblem.waiting_for_description)
    await message.answer(
        "🛠 <b>Опишите вашу проблему одним сообщением</b>\n\n"
        "Ваше сообщение будет передано модератору.\n\n"
        "Для отмены: /cancel",
        parse_mode="HTML"
    )


@dp.message(ReportProblem.waiting_for_description)
async def process_problem_description(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("⚠️ Опишите проблему текстом.", parse_mode="HTML")
        return

    problem_text = message.text.strip()

    if ADMIN_ID:
        try:
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(
                    text="🗣 Начать диалог со студентом",
                    callback_data=f"start_chat_{message.from_user.id}"
                )]
            ])

            await bot.send_message(
                ADMIN_ID,
                f"⚠️ <b>Новая жалоба</b>\n\n"
                f"👤 От: {message.from_user.full_name}\n"
                f"🆔 ID: <code>{message.from_user.id}</code>\n\n"
                f"📝 <b>Текст:</b>\n<i>{problem_text}</i>\n\n"
                f"🕐 {datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n"
                f"👇 Нажмите кнопку, чтобы начать диалог",
                parse_mode="HTML",
                reply_markup=keyboard
            )

            await message.answer(
                "✅ <b>Жалоба отправлена модератору</b>\n\nМодератор свяжется с вами в ближайшее время.",
                parse_mode="HTML",
                reply_markup=main_keyboard
            )
            write_log("жалоба", "передан человеку")
        except Exception as e:
            print(f"Ошибка: {e}")

    await state.clear()


@dp.callback_query(F.data.startswith("start_chat_"))
async def start_moderator_chat(callback: CallbackQuery, state: FSMContext):
    user_id = int(callback.data.replace("start_chat_", ""))
    await state.set_state(ModeratorChat.chatting_with_user)
    await state.update_data(target_user_id=user_id)

    await callback.message.answer(
        "🗣 <b>Режим прямой связи активирован!</b>\n\n"
        "Все ваши сообщения будут пересылаться студенту.\n\n"
        "Для завершения: /stop_chat",
        parse_mode="HTML"
    )

    try:
        await bot.send_message(
            user_id,
            "💬 <b>Модератор начал диалог с вами</b>\n\nТеперь вы можете общаться напрямую.",
            parse_mode="HTML"
        )
    except:
        pass

    await callback.answer()


@dp.message(Command("stop_chat"))
async def stop_moderator_chat(message: Message, state: FSMContext):
    data = await state.get_data()
    target_user_id = data.get("target_user_id")
    await state.clear()

    await message.answer("✅ <b>Диалог завершён</b>", parse_mode="HTML")

    if target_user_id:
        try:
            await bot.send_message(
                target_user_id,
                "💬 <b>Модератор завершил диалог</b>\n\nЕсли у вас остались вопросы, напишите снова.",
                parse_mode="HTML"
            )
        except:
            pass


@dp.message(ModeratorChat.chatting_with_user)
async def forward_moderator_message(message: Message, state: FSMContext):
    data = await state.get_data()
    target_user_id = data.get("target_user_id")

    if target_user_id:
        try:
            if message.text:
                await bot.send_message(
                    target_user_id,
                    f"💬 <b>Сообщение от модератора:</b>\n\n{message.text}",
                    parse_mode="HTML"
                )
            else:
                await message.forward(target_user_id)
            await message.answer("✅ Отправлено", parse_mode="HTML")
        except Exception as e:
            await message.answer(f"❌ Ошибка отправки: {e}", parse_mode="HTML")


# ==========================================
# 11. КОМАНДА /report
# ==========================================
@dp.message(Command("report"))
async def report_command(message: Message):
    if ADMIN_ID and message.from_user.id != ADMIN_ID:
        await message.answer(
            "⚠️ <b>Доступ запрещён</b>\n\nЭта команда доступна только администратору.",
            parse_mode="HTML"
        )
        return

    try:
        log_file = os.path.join(BASE_DIR, "logs", "events.jsonl")

        if not os.path.exists(log_file):
            await message.answer("📊 <b>Сводка</b>\n\nЖурнал событий пока пуст.", parse_mode="HTML")
            return

        with open(log_file, "r", encoding="utf-8") as f:
            lines = f.readlines()

        categories = {}
        for line in lines:
            try:
                event = json.loads(line)
                category = event.get("category", "неизвестно")
                categories[category] = categories.get(category, 0) + 1
            except:
                continue

        stats_text = ""
        for cat, count in sorted(categories.items(), key=lambda x: x[1], reverse=True):
            stats_text += f"• {cat}: <b>{count}</b>\n"

        await message.answer(
            f"📊 <b>Сводка по журналу</b>\n\n"
            f"📝 Всего событий: <b>{len(lines)}</b>\n\n"
            f"<b>По категориям:</b>\n{stats_text}",
            parse_mode="HTML"
        )
        write_log("Система", "Запрошена сводка /report")
    except Exception as e:
        await message.answer(f"❌ Ошибка чтения журнала: {e}", parse_mode="HTML")


# ==========================================
# 12. УНИВЕРСАЛЬНЫЙ ОБРАБОТЧИК
# ==========================================
@dp.message()
async def handle_message(message: Message, state: FSMContext):
    current_state = await state.get_state()
    if current_state:
        return

    text = message.text or ""
    category = classify(text)

    if category == "жалоба":
        await message.answer(
            "⚠️ <b>Передаю жалобу модератору</b>\n\nМодератор свяжется с вами в ближайшее время.",
            parse_mode="HTML",
            reply_markup=main_keyboard
        )
        write_log(category, "передан человеку")
        return

    if category == "заявка":
        await message.answer(
            "💡 <b>Хотите создать заявку?</b>\n\nНажмите кнопку «📝 Оставить заявку» ниже.",
            parse_mode="HTML",
            reply_markup=main_keyboard
        )
        write_log(category, "ответил")
        return

    if category == "вопрос по базе знаний":
        answer, score = find_answer(text)
        if answer:
            await message.answer(
                f"💡 <b>Ответ из базы знаний</b>\n\n{answer}",
                parse_mode="HTML",
                reply_markup=main_keyboard
            )
            write_log(category, "ответил")
            return

    await message.answer(
        "🤔 <b>Не нашёл ответа</b>\n\n"
        "Попробуйте:\n"
        "• Переформулировать вопрос\n"
        "• Нажать «📝 Оставить заявку»\n"
        "• Нажать «⚠️ Проблема»",
        parse_mode="HTML",
        reply_markup=main_keyboard
    )
    write_log(category, "отказал")


async def main():
    try:
        me = await bot.get_me()
        print(f"✅ BauSync запущен! @{me.username}")
        await dp.start_polling(bot)
    except Exception as e:
        print(f"Ошибка: {e}")


if __name__ == "__main__":
    asyncio.run(main())