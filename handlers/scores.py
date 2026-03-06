"""
Добавление баллов — инлайн-клавиатура с категориями
"""
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder

from services.score_service import record_action, get_full_status
from services.database import ensure_user
from services.clean_send import send_clean, edit_clean

router = Router()

# Категории действий для меню
ACTION_CATEGORIES = {
    "cat_energy": {
        "title": "🔥 Энергия и воздержание",
        "actions": [
            ("no_masturbation", "✅ День без мастурбации (+50)", 1),
            ("no_porn", "🚫 Без порно (+10)", 1),
            ("masturbation", "😔 Сорвался... (-60)", 1),
        ]
    },
    "cat_body": {
        "title": "💪 Физуха",
        "actions": [
            ("workout_done", "🏋️ Тренировка (+15)", 1),
            ("cold_shower", "🥶 Холодный душ (+10)", 1),
            ("walk_30min", "🚶 Прогулка 30 мин (+8)", 1),
            ("pullup_10", "🔼 10 подтягиваний (+5)", 10),  # value=10 подтягиваний
            ("pushup_10", "🔼 10 отжиманий (+3)", 10),
        ]
    },
    "cat_mind": {
        "title": "🧠 Учёба и мозг",
        "actions": [
            ("ege_study_60min", "📚 ЕГЭ 60 мин (+25)", 1),
            ("ege_study_30min", "📖 ЕГЭ 30 мин (+10)", 1),
            ("reading_30min", "📕 Чтение 30 мин (+8)", 1),
        ]
    },
    "cat_money": {
        "title": "💰 Деньги и блог",
        "actions": [
            ("blog_post_published", "🚀 Опубликовал пост (+30)", 1),
            ("blog_work_1h", "✍️ Работал над блогом 1ч (+15)", 1),
        ]
    },
    "cat_regime": {
        "title": "🌱 Режим и питание",
        "actions": [
            ("wake_without_phone", "☀️ Встал без телефона (+5)", 1),
            ("sleep_before_midnight", "🌙 Лёг до полуночи (+8)", 1),
            ("no_junk_food", "🥗 День без мусора (+10)", 1),
            ("fiber_meal", "🌾 Приём с клетчаткой (+5)", 1),
            ("water_2l", "💧 Выпил 2л воды (+5)", 1),
            ("no_games", "🚫 Без игр весь день (+10)", 1),
        ]
    },
    "cat_spirit": {
        "title": "🧘 Психика и ритуалы",
        "actions": [
            ("meditation_3min", "🧘 Медитация 3 мин (+7)", 1),
            ("gratitude_journal", "🙏 Запись благодарности (+5)", 1),
            ("goals_written", "🎯 Написал цели на завтра (+5)", 1),
            ("no_social_media_2h", "📵 2 часа без соцсетей (+8)", 1),
        ]
    },
    "cat_social": {
        "title": "🤝 Люди",
        "actions": [
            ("meaningful_conversation", "💬 Важный разговор (+10)", 1),
            ("helped_someone", "🤲 Помог кому-то (+8)", 1),
            ("carnegie_practice", "📚 Принцип Карнеги на деле (+7)", 1),
        ]
    },
}


def categories_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for cat_key, cat_data in ACTION_CATEGORIES.items():
        builder.row(InlineKeyboardButton(
            text=cat_data["title"],
            callback_data=f"cat_{cat_key}"
        ))
    builder.row(InlineKeyboardButton(text="◀️ Назад", callback_data="menu_main"))
    return builder.as_markup()


def actions_kb(cat_key: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if cat_key not in ACTION_CATEGORIES:
        return builder.as_markup()
    for action_key, label, value in ACTION_CATEGORIES[cat_key]["actions"]:
        builder.row(InlineKeyboardButton(
            text=label,
            callback_data=f"action_{action_key}_{value}"
        ))
    builder.row(InlineKeyboardButton(text="◀️ Категории", callback_data="menu_add"))
    return builder.as_markup()


@router.message(Command("add"))
async def cmd_add(msg: Message):
    ensure_user(msg.from_user.id)
    await send_clean(msg, "✅ *Что делал? Выбери категорию:*", reply_markup=categories_kb(), parse_mode="Markdown")


@router.callback_query(F.data == "menu_add")
async def cb_menu_add(cb: CallbackQuery):
    await edit_clean(cb.message, "✅ *Что делал? Выбери категорию:*", reply_markup=categories_kb())


@router.callback_query(F.data.startswith("cat_cat_"))
async def cb_category(cb: CallbackQuery):
    cat_key = cb.data.replace("cat_", "", 1)  # убираем первый 'cat_'
    if cat_key not in ACTION_CATEGORIES:
        await cb.answer("Категория не найдена")
        return
    cat = ACTION_CATEGORIES[cat_key]
    await edit_clean(cb.message, f"*{cat['title']}*\nВыбери действие:", reply_markup=actions_kb(cat_key))


@router.callback_query(F.data.startswith("action_"))
async def cb_action(cb: CallbackQuery):
    parts = cb.data.split("_")
    # action_KEY_VALUE — но KEY может содержать '_'
    # Формат: action_{action_key}_{value}
    # Парсим с конца
    value = float(parts[-1])
    action_key = "_".join(parts[1:-1])

    # Специальные случаи с value
    if action_key == "pullup_10":
        action_key = "pullup"
        value = 10
    elif action_key == "pushup_10":
        action_key = "pushup"
        value = 10

    uid = cb.from_user.id
    ensure_user(uid)
    result = record_action(uid, action_key, value)

    if "error" in result:
        await cb.answer(result["error"], show_alert=True)
        return

    earned = result["earned"]
    total = result["total_today"]
    target = result["target"]
    ratio = result["ratio"]
    reaction = result["reaction"]

    filled = int(ratio * 10)
    bar = "█" * filled + "░" * (10 - filled)

    sign = "+" if earned >= 0 else ""
    text = (
        f"{reaction}\n\n"
        f"📊 День: *{total}/{target}* [{bar}] {round(ratio*100)}%\n"
    )

    if result.get("no_mast_streak", 0) > 0:
        text += f"🔥 Стрик: *{result['no_mast_streak']} дней*"

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="➕ Ещё", callback_data="menu_add"),
        InlineKeyboardButton(text="📊 Статус", callback_data="menu_status"),
    )

    await edit_clean(cb.message, text, reply_markup=kb.as_markup())
    await cb.answer(f"{sign}{round(earned, 1)} баллов!")


@router.callback_query(F.data == "menu_status")
async def cb_status(cb: CallbackQuery):
    from handlers.commands import show_status
    await show_status(cb.message)
    await cb.answer()


@router.callback_query(F.data == "menu_main")
async def cb_main_menu(cb: CallbackQuery):
    from handlers.commands import main_menu_kb
    await edit_clean(cb.message, "🏠 *Главное меню*", reply_markup=main_menu_kb())
    await cb.answer()


@router.callback_query(F.data == "menu_week")
async def cb_week(cb: CallbackQuery):
    from services.score_service import generate_weekly_report
    report = generate_weekly_report(cb.from_user.id)
    from handlers.commands import main_menu_kb
    await edit_clean(cb.message, report, reply_markup=main_menu_kb())
    await cb.answer()
