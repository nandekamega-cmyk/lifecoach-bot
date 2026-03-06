"""
Чек-ин хендлеры — утро, вечер, FSM-диалог
"""
import random
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from services.database import ensure_user, add_journal_entry, get_today_log, get_streaks
from services.score_service import record_action, get_full_status
from services.ai_service import decision_engine, ask_ai
from services.clean_send import send_clean, edit_clean
from config import DAYTIME_MESSAGES

router = Router()


class MorningCheckin(StatesGroup):
    mood = State()
    energy = State()
    plan = State()
    no_masturbation = State()


class EveningCheckin(StatesGroup):
    mood = State()
    what_done = State()
    ege_today = State()
    tomorrow_goals = State()
    meditation = State()


def mood_kb(prefix: str) -> InlineKeyboardBuilder:
    builder = InlineKeyboardBuilder()
    emojis = ["😩", "😔", "😐", "🙂", "😊", "😁", "🔥", "⚡", "💥", "🚀"]
    row = []
    for i, e in enumerate(emojis, 1):
        row.append(InlineKeyboardButton(text=f"{e}{i}", callback_data=f"{prefix}_{i}"))
        if i % 5 == 0:
            builder.row(*row)
            row = []
    return builder


# ──────────────────────────────────────────────
# УТРЕННИЙ ЧЕК-ИН
# ──────────────────────────────────────────────

@router.message(Command("checkin"))
async def cmd_checkin(msg: Message, state: FSMContext):
    ensure_user(msg.from_user.id)
    s = get_full_status(msg.from_user.id)
    streak = s["no_mast_streak"]

    opener = random.choice([
        "☀️ Доброе утро! Новый день — новые возможности.",
        "🌅 Подъём! Каждое утро это шанс переписать сценарий.",
        "⚡ Встал — уже лучше большинства. Начнём чек-ин.",
    ])

    if streak > 0:
        opener += f"\n\n🔥 Стрик: *{streak} дней* без слива энергии. Держи!"

    opener += "\n\n*Как настроение с утра? (1–10)*"

    builder = mood_kb("morning_mood")
    await send_clean(msg, opener, reply_markup=builder.as_markup())
    await state.set_state(MorningCheckin.mood)


@router.callback_query(F.data.startswith("morning_mood_"))
async def cb_morning_mood(cb: CallbackQuery, state: FSMContext):
    mood = int(cb.data.split("_")[-1])
    await state.update_data(mood=mood)

    builder = mood_kb("morning_energy")
    await edit_clean(cb.message, f"Настроение: *{mood}/10* ✅\n\n*Уровень энергии прямо сейчас?*", reply_markup=builder.as_markup())
    await state.set_state(MorningCheckin.energy)
    await cb.answer()


@router.callback_query(F.data.startswith("morning_energy_"))
async def cb_morning_energy(cb: CallbackQuery, state: FSMContext):
    energy = int(cb.data.split("_")[-1])
    await state.update_data(energy=energy)

    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Да, не срывался", callback_data="mast_no"),
        InlineKeyboardButton(text="😔 Сорвался...", callback_data="mast_yes"),
    )

    await edit_clean(
        cb.message,
        f"Энергия: *{energy}/10* ✅\n\n🔥 *Вчера держал воздержание?*",
        reply_markup=builder.as_markup(),
    )
    await state.set_state(MorningCheckin.no_masturbation)
    await cb.answer()


@router.callback_query(F.data.in_(["mast_no", "mast_yes"]))
async def cb_masturbation(cb: CallbackQuery, state: FSMContext):
    held = cb.data == "mast_no"
    await state.update_data(held_masturbation=held)

    if held:
        result = record_action(cb.from_user.id, "no_masturbation")
        streak = result.get("no_mast_streak", 0)
        response = f"🔥 *Держишь стрик!* {streak} дней — это {_streak_comment(streak)}\n\n"
    else:
        record_action(cb.from_user.id, "masturbation")
        response = (
            "😔 Срыв. Честность с собой — это уже сила.\n"
            "Разбери: *что привело*? Скука? Стресс? Триггер?\n"
            "Стрик обнулён, но ты не обнулён.\n\n"
        )

    await edit_clean(
        cb.message,
        response + "*Напиши 1-2 конкретные задачи на сегодня:*\n_(например: ЕГЭ 60 мин, написать пост)_",
    )
    await state.set_state(MorningCheckin.plan)
    await cb.answer()


@router.message(MorningCheckin.plan)
async def morning_plan(msg: Message, state: FSMContext):
    data = await state.get_data()
    plan = msg.text

    # Сохраняем в журнал
    add_journal_entry(msg.from_user.id, "morning_plan", f"Настроение:{data.get('mood')}, Энергия:{data.get('energy')}, План:{plan}")

    # Обновляем mood/energy в базе
    from services.database import get_conn
    from datetime import date
    conn = get_conn()
    conn.execute(
        "UPDATE daily_logs SET mood=?, energy=? WHERE user_id=? AND log_date=?",
        (data.get("mood", 5), data.get("energy", 5), msg.from_user.id, date.today().isoformat())
    )
    conn.commit()
    conn.close()

    s = get_full_status(msg.from_user.id)

    # Решаем, нужен ли ИИ
    context = {"score_ratio": s["ratio"], "no_mast_streak": s["no_mast_streak"]}
    use_ai, reason = decision_engine.should_use_ai(
        msg.from_user.id, f"утренний план: {plan}", context
    )

    if use_ai and data.get("energy", 5) <= 4:
        ai_prompt = (
            f"Человек начинает день с энергией {data.get('energy')}/10 и настроением {data.get('mood')}/10. "
            f"Его план: {plan}. "
            f"Дай короткое мотивирующее напутствие и один конкретный лайфхак для старта дня."
        )
        ai_response = await ask_ai(msg.from_user.id, ai_prompt, context, reason)
        result_text = f"✅ *Чек-ин принят!*\n\nПлан записан: _{plan}_\n\n{ai_response}"
    else:
        motivations = [
            f"✅ *Принято!* Сегодня у тебя есть план — значит, есть шанс.\n\n_{plan}_\n\n💪 Действуй!",
            f"✅ *Отлично!* _{plan}_ — конкретно и чётко.\n\n🎯 Первую задачу делай до 12:00.",
            f"✅ *Записал.* Теперь начни с самого сложного пункта. Это твой главный принцип.",
        ]
        result_text = random.choice(motivations)

    result_text += f"\n\n📊 Текущий балл: *{s['points_today']}/{s['target_today']}*"

    from handlers.commands import main_menu_kb
    await send_clean(msg, result_text, reply_markup=main_menu_kb())
    await state.clear()


def _streak_comment(days: int) -> str:
    if days >= 30: return "месяц мощи! Ты на другом уровне."
    if days >= 14: return "две недели! Тело и мозг перестраиваются."
    if days >= 7: return "неделя! Уже чувствуешь разницу?"
    if days >= 3: return "3+ дня — привычка начинает формироваться."
    return "начало пути. Каждый день — кирпич."


# ──────────────────────────────────────────────
# ВЕЧЕРНИЙ РИТУАЛ
# ──────────────────────────────────────────────

@router.message(Command("evening"))
async def cmd_evening(msg: Message, state: FSMContext):
    ensure_user(msg.from_user.id)
    s = get_full_status(msg.from_user.id)

    points = s["points_today"]
    target = s["target_today"]
    ratio = s["ratio"]
    status_emoji = s["status_emoji"]

    filled = int(ratio * 10)
    bar = "█" * filled + "░" * (10 - filled)

    opener = (
        f"🌙 *Вечерний ритуал*\n\n"
        f"{status_emoji} День: *{points}/{target}* [{bar}]\n\n"
        f"*Как чувствуешь себя сейчас? (1–10)*"
    )
    builder = mood_kb("evening_mood")
    await send_clean(msg, opener, reply_markup=builder.as_markup())
    await state.set_state(EveningCheckin.mood)


@router.callback_query(F.data.startswith("checkin_evening"))
async def cb_evening_start(cb: CallbackQuery, state: FSMContext):
    await cmd_evening(cb.message, state)
    await cb.answer()


@router.callback_query(F.data.startswith("checkin_morning"))
async def cb_morning_start(cb: CallbackQuery, state: FSMContext):
    await cmd_checkin(cb.message, state)
    await cb.answer()


@router.callback_query(F.data.startswith("evening_mood_"))
async def cb_evening_mood(cb: CallbackQuery, state: FSMContext):
    mood = int(cb.data.split("_")[-1])
    await state.update_data(evening_mood=mood)

    await edit_clean(
        cb.message,
        f"Настроение: *{mood}/10*\n\n📚 *Занимался ЕГЭ сегодня?*",
        reply_markup=InlineKeyboardBuilder().row(
            InlineKeyboardButton(text="✅ Да, 60+ мин", callback_data="ege_60"),
            InlineKeyboardButton(text="⚡ Да, 30 мин", callback_data="ege_30"),
            InlineKeyboardButton(text="❌ Нет", callback_data="ege_0"),
        ).as_markup(),
    )
    await state.set_state(EveningCheckin.ege_today)
    await cb.answer()


@router.callback_query(F.data.in_(["ege_60", "ege_30", "ege_0"]))
async def cb_ege(cb: CallbackQuery, state: FSMContext):
    if cb.data == "ege_60":
        record_action(cb.from_user.id, "ege_study_60min")
        ege_text = "📚 60 мин ЕГЭ зачтено! +25 баллов"
    elif cb.data == "ege_30":
        record_action(cb.from_user.id, "ege_study_30min")
        ege_text = "📖 30 мин ЕГЭ зачтено! +10 баллов"
    else:
        from services.database import get_today_log
        from datetime import date
        log = get_today_log(cb.from_user.id)
        import json
        actions = json.loads(log.get("actions", "{}"))
        if "ege_study_60min" not in actions and "ege_study_30min" not in actions:
            record_action(cb.from_user.id, "missed_ege_day")
            ege_text = "❌ ЕГЭ пропущен. -20 баллов. Завтра обязательно!"
        else:
            ege_text = "✅ ЕГЭ уже записан сегодня."

    await state.update_data(ege_text=ege_text)
    await edit_clean(
        cb.message,
        f"{ege_text}\n\n✍️ *Напиши 2-3 цели на завтра:*\n_(конкретно: 60 мин математика ЕГЭ, написать пост о...)_",
    )
    await state.set_state(EveningCheckin.tomorrow_goals)
    await cb.answer()


@router.message(EveningCheckin.tomorrow_goals)
async def evening_goals(msg: Message, state: FSMContext):
    goals = msg.text
    await state.update_data(tomorrow_goals=goals)

    # Записываем цели на завтра
    record_action(msg.from_user.id, "goals_written")
    add_journal_entry(msg.from_user.id, "tomorrow_goals", goals)

    await send_clean(
        msg,
        f"🎯 *Цели на завтра записаны:*\n_{goals}_\n\n"
        "🧘 *Время мини-медитации (3 минуты)*\n\n"
        "Закрой глаза. Сделай 5 глубоких вдохов.\n"
        "Представь себя через год — ты живёшь в Москве, зарабатываешь 500к, ты сделал это.\n\n"
        "_Напиши 'готово' когда закончишь медитацию_",
    )
    await state.set_state(EveningCheckin.meditation)


@router.message(EveningCheckin.meditation)
async def evening_meditation(msg: Message, state: FSMContext):
    data = await state.get_data()
    uid = msg.from_user.id

    record_action(uid, "meditation_3min")
    s = get_full_status(uid)

    # Вечером используем ИИ для анализа
    context = {
        "score_ratio": s["ratio"],
        "no_mast_streak": s["no_mast_streak"],
        "mood": data.get("evening_mood", 5),
        "declining_days": s["declining_days"],
        "is_evening_checkin": True
    }
    use_ai, reason = decision_engine.should_use_ai(uid, "вечерний итог дня", context)

    if use_ai:
        ai_prompt = (
            f"Итог дня: {round(s['ratio']*100)}% от таргета, настроение {data.get('evening_mood')}/10. "
            f"Стрик воздержания: {s['no_mast_streak']} дней. "
            f"Цели на завтра: {data.get('tomorrow_goals', '')}. "
            f"Дай краткий анализ и мотивацию на ночь — и один конкретный совет на завтра."
        )
        ai_msg = await ask_ai(uid, ai_prompt, context, reason)
    else:
        if s["ratio"] >= 0.75:
            ai_msg = "🏆 Зелёный день! Ты выполнил план. Это и есть путь к Москве."
        elif s["ratio"] >= 0.5:
            ai_msg = "🟡 Средний день. Посмотри что пропустил — и поставь это первым завтра."
        else:
            ai_msg = "🔴 День не получился. Но ты здесь, ты честен с собой. Это уже победа. Завтра — чистый лист."

    final = (
        f"🌙 *Вечерний ритуал завершён*\n\n"
        f"📊 Итог: *{s['points_today']}/{s['target_today']}* ({round(s['ratio']*100)}%)\n"
        f"🔥 Стрик: *{s['no_mast_streak']} дней*\n\n"
        f"{ai_msg}\n\n"
        f"😴 Ложись до полуночи — это ещё +8 баллов!"
    )

    from handlers.commands import main_menu_kb
    await send_clean(msg, final, reply_markup=main_menu_kb())
    await state.clear()
