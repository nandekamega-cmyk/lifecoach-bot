"""
Основные команды бота
"""
from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from services.database import ensure_user, init_db
from services.score_service import get_full_status, generate_weekly_report
from services.clean_send import send_clean, edit_clean
from config import BIG_GOALS

router = Router()


def main_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Добавить действие", callback_data="menu_add"),
        InlineKeyboardButton(text="📊 Мой статус", callback_data="menu_status"),
    )
    builder.row(
        InlineKeyboardButton(text="🌅 Утренний чек-ин", callback_data="checkin_morning"),
        InlineKeyboardButton(text="🌙 Вечерний ритуал", callback_data="checkin_evening"),
    )
    builder.row(
        InlineKeyboardButton(text="📈 Статистика недели", callback_data="menu_week"),
        InlineKeyboardButton(text="🆘 Мне плохо", callback_data="crisis_mode"),
    )
    builder.row(
        InlineKeyboardButton(text="🎯 Мои цели", callback_data="menu_goals"),
        InlineKeyboardButton(text="📖 Журнал", callback_data="menu_journal"),
    )
    return builder.as_markup()


@router.message(Command("start"))
async def cmd_start(msg: Message):
    init_db()
    ensure_user(msg.from_user.id, msg.from_user.username or "")

    text = (
        "👋 *Привет, Архитектор своей жизни!*\n\n"
        "Я — твой персональный коуч. Я знаю твои цели:\n"
        "💰 500 000 руб/месяц\n"
        "🏙️ Самостоятельная жизнь в Москве\n"
        "📚 Сдать ЕГЭ\n"
        "📣 Развить блог\n\n"
        "Система проста:\n"
        "• Каждый день — набираешь баллы за хорошие действия\n"
        "• Стрик воздержания = мужская энергия = результаты\n"
        "• Я слежу, напоминаю, мотивирую и анализирую\n\n"
        "🔥 *Начнём?*"
    )
    await send_clean(msg, text, reply_markup=main_menu_kb(), parse_mode="Markdown")


@router.message(Command("menu"))
async def cmd_menu(msg: Message):
    await send_clean(msg, "🏠 *Главное меню*", reply_markup=main_menu_kb(), parse_mode="Markdown")


@router.message(Command("status"))
async def cmd_status(msg: Message):
    await show_status(msg)


@router.message(Command("week"))
async def cmd_week(msg: Message):
    report = generate_weekly_report(msg.from_user.id)
    await send_clean(msg, report, parse_mode="Markdown")


@router.message(Command("help"))
async def cmd_help(msg: Message):
    help_text = (
        "📖 *Команды:*\n\n"
        "/start — старт\n"
        "/status — мой статус и баллы сегодня\n"
        "/add — добавить действие\n"
        "/checkin — утренний чек-ин\n"
        "/evening — вечерний ритуал\n"
        "/week — отчёт за неделю\n"
        "/goals — мои большие цели\n"
        "/journal — написать в журнал\n"
        "/crisis — режим поддержки\n"
        "/menu — главное меню\n\n"
        "💬 *Или просто пиши мне* — я пойму контекст и отвечу."
    )
    await send_clean(msg, help_text, parse_mode="Markdown")


async def show_status(msg: Message):
    uid = msg.from_user.id
    s = get_full_status(uid)

    # Прогресс-бар
    ratio = s["ratio"]
    filled = int(ratio * 10)
    bar = "█" * filled + "░" * (10 - filled)

    text = (
        f"📊 *ТВОЙ СТАТУС*\n\n"
        f"{s['status_emoji']} Сегодня: *{s['points_today']} / {s['target_today']}* баллов {s['trend']}\n"
        f"[{bar}] {round(ratio*100)}%\n\n"
        f"🎮 *{s['level_name']}*\n"
        f"_{s['level_desc']}_\n"
        f"До следующего уровня: {s['next_level']['needed']} баллов\n\n"
        f"🔥 Стрик воздержания: *{s['no_mast_streak']} дней*\n"
        f"🏆 Рекорд: {s['best_no_mast']} дней\n"
        f"📚 ЕГЭ-стрик: {s['ege_streak']} дней\n"
        f"💪 Тренировочный стрик: {s['workout_streak']} дней\n\n"
        f"⭐ Всего баллов: *{s['total_points']}*"
    )

    if s["patterns"].get("risky_days"):
        text += f"\n\n⚠️ Твои слабые дни: {', '.join(s['patterns']['risky_days'])}"

    await send_clean(msg, text, reply_markup=main_menu_kb(), parse_mode="Markdown")
