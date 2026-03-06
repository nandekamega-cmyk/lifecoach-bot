"""
Хендлер целей
"""
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder

from services.database import get_goals, update_goal
from config import BIG_GOALS

router = Router()


@router.message(Command("goals"))
async def cmd_goals(msg: Message):
    await show_goals(msg)


@router.callback_query(F.data == "menu_goals")
async def cb_goals(cb: CallbackQuery):
    await show_goals(cb.message)
    await cb.answer()


async def show_goals(msg: Message):
    uid = msg.from_user.id if hasattr(msg, 'from_user') and msg.from_user else msg.chat.id
    goals = get_goals(uid)

    text = "🎯 *МОИ БОЛЬШИЕ ЦЕЛИ*\n\n"

    goal_configs = {
        "money":  ("💰", "500 000 руб/месяц", 500000, "₽"),
        "moscow": ("🏙️", "Переезд в Москву", 100, "%"),
        "ege":    ("📚", "Сдать ЕГЭ", 100, "баллов"),
        "blog":   ("📣", "Подписчики блога", 10000, "подп."),
    }

    for key, (emoji, title, max_val, unit) in goal_configs.items():
        current = goals.get(key, 0)
        progress = min(current / max_val * 100, 100)
        filled = int(progress / 10)
        bar = "█" * filled + "░" * (10 - filled)
        text += f"{emoji} *{title}*\n[{bar}] {round(progress)}%\nТекущее: {current} {unit}\n\n"

    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="💰 Обновить доход", callback_data="goal_update_money"),
        InlineKeyboardButton(text="📣 Обновить блог", callback_data="goal_update_blog"),
    )
    builder.row(
        InlineKeyboardButton(text="📚 Обновить ЕГЭ", callback_data="goal_update_ege"),
        InlineKeyboardButton(text="🏙️ % к Москве", callback_data="goal_update_moscow"),
    )
    builder.row(InlineKeyboardButton(text="◀️ Меню", callback_data="menu_main"))

    await msg.answer(text, reply_markup=builder.as_markup(), parse_mode="Markdown")


@router.callback_query(F.data.startswith("goal_update_"))
async def cb_goal_update(cb: CallbackQuery):
    goal_key = cb.data.replace("goal_update_", "")
    prompts = {
        "money": "💰 Введи текущий месячный доход в рублях (просто число):",
        "blog": "📣 Введи текущее число подписчиков:",
        "ege": "📚 Введи твой последний тестовый балл ЕГЭ (0-100):",
        "moscow": "🏙️ Насколько ты близок к переезду в %? (0-100):",
    }
    await cb.message.edit_text(prompts.get(goal_key, "Введи значение:"))
    # Сохраняем ключ во временном хранилище через callback_data
    await cb.answer(f"Введи значение для {goal_key}")
