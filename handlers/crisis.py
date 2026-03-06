"""
Кризисный режим и обработка свободного текста
"""
import random
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from services.ai_service import ask_ai, decision_engine
from services.score_service import get_full_status
from services.database import ensure_user, add_journal_entry
from services.clean_send import send_clean, edit_clean

router = Router()


class CrisisState(StatesGroup):
    talking = State()


CRISIS_RESOURCES = (
    "📞 *Если совсем тяжело:*\n"
    "• Телефон доверия: 8-800-2000-122 (бесплатно, РФ)\n"
    "• Онлайн-чат: pomoschryadom.ru\n\n"
    "Я рядом, но живой человек важнее."
)

CRISIS_FIRST_STEPS = [
    "1️⃣ Встань прямо сейчас\n2️⃣ Выйди на улицу на 10 минут\n3️⃣ Выпей стакан воды",
    "1️⃣ Сделай 5 глубоких вдохов (4 сек вдох, 7 держишь, 8 выдох)\n2️⃣ Прими холодный душ\n3️⃣ Напиши что тебя беспокоит",
    "1️⃣ Отложи телефон на 20 минут\n2️⃣ Ляг на пол и подыши\n3️⃣ Позвони кому-то близкому",
]


@router.message(Command("crisis"))
async def cmd_crisis(msg: Message, state: FSMContext):
    await trigger_crisis(msg, state)


@router.callback_query(F.data == "crisis_mode")
async def cb_crisis(cb: CallbackQuery, state: FSMContext):
    await trigger_crisis(cb.message, state)
    await cb.answer()


async def trigger_crisis(msg: Message, state: FSMContext):
    uid = msg.from_user.id
    ensure_user(uid)

    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="😤 Стресс/тревога", callback_data="crisis_type_stress"),
        InlineKeyboardButton(text="😞 Хочу всё бросить", callback_data="crisis_type_quit"),
    )
    builder.row(
        InlineKeyboardButton(text="😔 Сорвался, стыдно", callback_data="crisis_type_relapse"),
        InlineKeyboardButton(text="🌑 Совсем темно", callback_data="crisis_type_dark"),
    )
    builder.row(
        InlineKeyboardButton(text="💬 Просто поговори со мной", callback_data="crisis_type_talk"),
    )

    await send_clean(msg, "🆘 *Режим поддержки*\n\nЯ здесь. Что происходит?", reply_markup=builder.as_markup())
    await state.set_state(CrisisState.talking)


@router.callback_query(F.data.startswith("crisis_type_"))
async def cb_crisis_type(cb: CallbackQuery, state: FSMContext):
    crisis_type = cb.data.replace("crisis_type_", "")
    uid = cb.from_user.id
    s = get_full_status(uid)
    context = {
        "score_ratio": s["ratio"],
        "no_mast_streak": s["no_mast_streak"],
        "crisis_type": crisis_type
    }

    if crisis_type == "stress":
        user_msg = "У меня стресс и тревога, не могу успокоиться"
        steps = random.choice(CRISIS_FIRST_STEPS)
        immediate = f"🧘 *Прямо сейчас:*\n{steps}"

    elif crisis_type == "quit":
        user_msg = "Хочу бросить всё, нет мотивации, устал"
        immediate = (
            "💡 *Стоп.*\n\n"
            "Желание бросить — это не сигнал остановиться.\n"
            "Это сигнал что ты слишком долго тянул в одиночку.\n\n"
            "Один вопрос: *что именно ты хочешь бросить?*"
        )

    elif crisis_type == "relapse":
        user_msg = "Сорвался, стыжусь себя, чувствую себя слабым"
        immediate = (
            "💪 *Слушай.*\n\n"
            "Срыв — это данные, не приговор.\n"
            "Каждый великий человек падал. Разница — они вставали.\n\n"
            "Вопрос не «почему я такой слабый?»\n"
            "Вопрос — «что привело к срыву и как я это устраняю?»"
        )

    elif crisis_type == "dark":
        user_msg = "Всё очень плохо, темно на душе, нет сил"
        immediate = (
            "🌑→🌅 *Я слышу тебя.*\n\n"
            "Это очень тяжело — когда темно и нет сил.\n"
            "Ты не один в этом.\n\n"
            + CRISIS_RESOURCES
        )

    else:  # talk
        user_msg = "Хочу просто поговорить"
        immediate = "💬 Я слушаю. Напиши — что на душе?"

    # Всегда используем ИИ для кризиса (резервируем)
    ai_response = await ask_ai(uid, user_msg, context, "crisis", max_tokens=500)

    full_response = f"{immediate}\n\n---\n\n{ai_response}"

    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📝 Записать в журнал", callback_data="journal_crisis"),
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="menu_main"),
    )

    await edit_clean(cb.message, full_response, reply_markup=builder.as_markup())
    add_journal_entry(uid, "crisis", f"тип:{crisis_type}, ответ ИИ получен")
    await cb.answer()


# ──────────────────────────────────────────────
# УМНЫЙ ОБРАБОТЧИК СВОБОДНОГО ТЕКСТА
# ──────────────────────────────────────────────

@router.message(F.text)
async def handle_free_text(msg: Message, state: FSMContext):
    """Обрабатываем любое свободное сообщение умно"""
    uid = msg.from_user.id
    ensure_user(uid)
    text = msg.text.lower()

    # Проверяем активные состояния FSM
    current_state = await state.get_state()
    if current_state:
        return  # FSM сам обрабатывает

    s = get_full_status(uid)
    context = {
        "score_ratio": s["ratio"],
        "no_mast_streak": s["no_mast_streak"],
        "declining_days": s["declining_days"],
    }

    # Определяем нужен ли ИИ
    use_ai, reason = decision_engine.should_use_ai(uid, msg.text, context)

    if reason == "no_limit_crisis":
        # Кризис, но лимит исчерпан
        await msg.answer(
            "🆘 Слышу тебя. Лимиты ИИ исчерпаны, но вот что важно прямо сейчас:\n\n"
            "1. Встань и выйди на улицу\n"
            "2. Позвони кому-то близкому\n"
            "3. Сделай 10 глубоких вдохов\n\n"
            "Ты сильнее, чем думаешь. Это временно.\n\n"
            + CRISIS_RESOURCES,
            parse_mode="Markdown"
        )
        return

    if use_ai:
        thinking = await send_clean(msg, "🤔 _думаю..._")
        response = await ask_ai(uid, msg.text, context, reason)
        try:
            await thinking.delete()
        except Exception:
            pass
        from handlers.commands import main_menu_kb
        await send_clean(msg, response, reply_markup=main_menu_kb())
    else:
        # Умные ответы без ИИ
        if any(w in text for w in ["привет", "hi", "хей", "здарова"]):
            await send_clean(
                msg,
                f"👋 Привет! Готов к работе.\n\n"
                f"📊 Сегодня: *{s['points_today']}/{s['target_today']}* баллов\n"
                f"🔥 Стрик: *{s['no_mast_streak']} дней*\n\nЧто делаем?",
            )
        elif any(w in text for w in ["балл", "очки", "счёт", "счет"]):
            await send_clean(
                msg,
                f"📊 *Сегодня: {s['points_today']}/{s['target_today']}* ({round(s['ratio']*100)}%)\n"
                f"🎮 {s['level_name']}\n"
                f"🔥 Стрик: {s['no_mast_streak']} дней\n\n/add — добавить действие",
            )
        elif any(w in text for w in ["цель", "план", "москва", "500", "деньг"]):
            await send_clean(
                msg,
                "🎯 *Твои большие цели:*\n\n"
                "💰 500 000 руб/месяц\n"
                "🏙️ Переезд в Москву\n"
                "📚 Сдать ЕГЭ\n"
                "📣 Развить блог\n\n"
                "Каждое действие сегодня — кирпич в этот фундамент.",
            )
        else:
            from handlers.commands import main_menu_kb
            await send_clean(msg, "💡 Используй меню или напиши что-то конкретное — я пойму.", reply_markup=main_menu_kb())
