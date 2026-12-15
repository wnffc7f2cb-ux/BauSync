"""
Генератор брендированных изображений BauSync 🦉
Создаёт аватарку и карточки в стиле МГТУ им. Баумана
"""
import os
import io
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")

# 🎨 Фирменные цвета МГТУ
BLUE_DARK = (0, 55, 120)
BLUE_MAIN = (0, 90, 180)
BLUE_LIGHT = (40, 140, 220)
WHITE = (255, 255, 255)
LIGHT_BLUE = (215, 235, 255)
GOLD = (255, 200, 60)


def get_font(size, bold=False):
    """Подбирает шрифт с поддержкой кириллицы (macOS)"""
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Georgia.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def make_gradient(width, height, color_top, color_bottom):
    """Создаёт вертикальный градиент"""
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        ratio = y / height
        r = int(color_top[0] + (color_bottom[0] - color_top[0]) * ratio)
        g = int(color_top[1] + (color_bottom[1] - color_top[1]) * ratio)
        b = int(color_top[2] + (color_bottom[2] - color_top[2]) * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))
    return img


def draw_owl(draw, cx, cy, r, body=WHITE, pupil=BLUE_MAIN, beak=GOLD):
    """Рисует минималистичную сову 🦉"""
    w = max(4, r // 10)
    # Ушки-кисточки
    draw.polygon([
        (cx - r + 8, cy - r + 30),
        (cx - r // 2, cy - r - r // 3),
        (cx - r // 3, cy - r + 40)
    ], fill=body)
    draw.polygon([
        (cx + r - 8, cy - r + 30),
        (cx + r // 2, cy - r - r // 3),
        (cx + r // 3, cy - r + 40)
    ], fill=body)
    # Голова
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=body, width=w)
    # Глаза
    eye_r = int(r * 0.30)
    for ex in (cx - int(r * 0.42), cx + int(r * 0.42)):
        ey = cy - int(r * 0.15)
        draw.ellipse([ex - eye_r, ey - eye_r, ex + eye_r, ey + eye_r], fill=body)
        p_r = int(r * 0.13)
        draw.ellipse([ex - p_r, ey - p_r, ex + p_r, ey + p_r], fill=pupil)
    # Клюв
    draw.polygon([
        (cx, cy + int(r * 0.45)),
        (cx - int(r * 0.16), cy + int(r * 0.12)),
        (cx + int(r * 0.16), cy + int(r * 0.12)),
    ], fill=beak)


def make_avatar(size=512):
    """Аватарка бота 512x512"""
    img = make_gradient(size, size, BLUE_MAIN, BLUE_DARK)
    draw = ImageDraw.Draw(img)

    draw_owl(draw, size // 2, int(size * 0.36), int(size * 0.22))

    font_title = get_font(int(size * 0.13), bold=True)
    font_sub = get_font(int(size * 0.055))

    bbox = draw.textbbox((0, 0), "BauSync", font=font_title)
    draw.text(((size - (bbox[2] - bbox[0])) // 2, int(size * 0.66)), "BauSync", font=font_title, fill=WHITE)

    bbox2 = draw.textbbox((0, 0), "МГТУ им. Баумана", font=font_sub)
    draw.text(((size - (bbox2[2] - bbox2[0])) // 2, int(size * 0.83)), "МГТУ им. Баумана", font=font_sub,
              fill=LIGHT_BLUE)

    return img


def make_welcome_card(name):
    """Карточка приветствия с именем пользователя"""
    w, h = 1000, 620
    img = make_gradient(w, h, BLUE_MAIN, BLUE_DARK)
    draw = ImageDraw.Draw(img)

    draw_owl(draw, w // 2, 190, 95)

    font_title = get_font(56, bold=True)
    text = f"Здравствуйте, {name}!"
    bbox = draw.textbbox((0, 0), text, font=font_title)
    draw.text(((w - (bbox[2] - bbox[0])) // 2, 340), text, font=font_title, fill=WHITE)

    font_sub = get_font(32)
    sub = "BauSync — ИИ-ассистент МГТУ им. Баумана"
    bbox2 = draw.textbbox((0, 0), sub, font=font_sub)
    draw.text(((w - (bbox2[2] - bbox2[0])) // 2, 430), sub, font=font_sub, fill=LIGHT_BLUE)

    return img


def make_request_card(req):
    """Карточка созданной заявки"""
    w, h = 1000, 760
    img = make_gradient(w, h, BLUE_LIGHT, BLUE_DARK)
    draw = ImageDraw.Draw(img)

    # Логотип сверху
    draw_owl(draw, 90, 85, 45)
    font_brand = get_font(30, bold=True)
    draw.text((155, 65), "BauSync · МГТУ", font=font_brand, fill=WHITE)

    # Заголовок
    font_title = get_font(50, bold=True)
    draw.text((60, 160), "✅ Заявка создана", font=font_title, fill=WHITE)

    # Разделитель
    draw.line([(60, 240), (w - 60, 240)], fill=WHITE, width=2)

    # Данные заявки
    font_line = get_font(33)
    lines = [
        f"🎫  Номер: {req['request_id']}",
        f"👤  Студент: {req['student']}",
        f"🎓  Группа: {req['group']}",
        f"👨‍🏫  Преподаватель: {req['teacher']}",
        f"📚  Дисциплина: {req['subject']}",
        f"📅  {req['date']}  ·  ⏰ {req['time']}",
    ]
    y = 275
    for ln in lines:
        draw.text((60, y), ln, font=font_line, fill=WHITE)
        y += 58

    # Футер
    draw.line([(60, h - 90), (w - 60, h - 90)], fill=WHITE, width=2)
    font_foot = get_font(26)
    draw.text((60, h - 68), "BauSync · МГТУ им. Баумана", font=font_foot, fill=LIGHT_BLUE)

    return img


def img_to_bytes(img):
    """Преобразует картинку в байты для отправки в Telegram"""
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


def save_all():
    """Генерирует аватарку в папку assets/"""
    os.makedirs(ASSETS_DIR, exist_ok=True)
    make_avatar().save(os.path.join(ASSETS_DIR, "avatar.png"))
    print("✅ Аватарка сохранена: assets/avatar.png")


if __name__ == "__main__":
    save_all()