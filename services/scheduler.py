"""
Планировщик — утренние/дневные/вечерние сообщения + рандомные цитаты
"""
import asyncio
import logging
import random
from datetime import datetime, time, date
from aiogram import Bot

from config import YOUR_TELEGRAM_ID, CARNEGIE_QUOTES, MORNING_MESSAGES, DAYTIME_MESSAGES, EVENING_MESSAGES
from services.database import get_user, get_today_log, get_streaks, init_db, update_streak
from services.score_service import get_full_status
from services.clean_send import send_clean

logger = logging.getLogger(__name__)


async def send_morning_checkin(bot: Bot, user_id: int):
    """Утренний чек-ин — 7:00–9:00"""
    try:
        status = get_full_status(user_id)
        streak = status["no_mast_streak"]
        target = status["target_today"]

        msg = random.choice(MORNING_MESSAGES)
        msg += f"\n\n🎯 Твой таргет сегодня: *{target} баллов*"

        if streak > 0:
            msg += f"\n🔥 Стрик воздержания: *{streak} дней* — не сломай!"

        if status["patterns"].get("risky_days"):
            today_wd = datetime.now().strftime("%a")
            wd_ru = {"Mon":"Пн","Tue":"Вт","Wed":"Ср","Thu":"Чт","Fri":"Пт","Sat":"Сб","Sun":"Вс"}
            today_ru = wd_ru.get(today_wd, "")
            if today_ru in status["patterns"]["risky_days"]:
                msg += f"\n\n⚠️ Сегодня *{today_ru}* — исторически твой слабый день. Будь начеку!"

        msg += "\n\n_/checkin — начать утренний чек-ин\n/add — добавить баллы_"

        await send_clean(bot, msg, user_id=user_id)
        logger.info(f"Morning checkin sent to {user_id}")
    except Exception as e:
        logger.error(f"Morning send error: {e}")


async def send_daytime_ping(bot: Bot, user_id: int):
    """Дневной пинг — случайное время между 12:00 и 17:00"""
    try:
        status = get_full_status(user_id)
        ratio = status["ratio"]

        msg = random.choice(DAYTIME_MESSAGES)

        if ratio < 0.3:
            msg += f"\n\n📊 Пока {status['points_today']}/{status['target_today']} баллов — ещё можно всё исправить!"
        elif ratio >= 0.6:
            msg += f"\n\n✅ Уже {status['points_today']}/{status['target_today']} — хороший темп!"

        # Иногда добавляем цитату Карнеги
        if random.random() < 0.4:
            msg += f"\n\n💬 {random.choice(CARNEGIE_QUOTES)}"

        await send_clean(bot, msg, user_id=user_id)
    except Exception as e:
        logger.error(f"Daytime ping error: {e}")


async def send_evening_checkin(bot: Bot, user_id: int):
    """Вечерний чек-ин — 20:00–22:00"""
    try:
        status = get_full_status(user_id)
        ratio = status["ratio"]
        points = status["points_today"]
        target = status["target_today"]
        status_emoji = status["status_emoji"]

        msg = random.choice(EVENING_MESSAGES)
        msg += f"\n\n{status_emoji} Сегодня: *{points}/{target}* ({round(ratio*100)}%)"

        if ratio >= 0.75:
            msg += "\n\n🏆 Зелёный день! Ты сделал это."
        elif ratio >= 0.5:
            msg += "\n\n🟡 Неплохо, но есть куда расти. Что пропустил сегодня?"
        else:
            msg += "\n\n🔴 День не получился. Что пошло не так? Разбери это сейчас, чтобы завтра не повторить."

        msg += "\n\n_/evening — вечерний ритуал (цели на завтра + медитация)_"

        await send_clean(bot, msg, user_id=user_id)
    except Exception as e:
        logger.error(f"Evening send error: {e}")


async def send_random_carnegie(bot: Bot, user_id: int):
    """Рандомная цитата Карнеги в течение дня"""
    try:
        quote = random.choice(CARNEGIE_QUOTES)
        await send_clean(
            bot,
            f"💡 *Мысль дня:*\n\n{quote}",
            user_id=user_id,
        )
    except Exception as e:
        logger.error(f"Carnegie quote error: {e}")


async def midnight_reset(bot: Bot, user_id: int):
    """Полуночный сброс — обновляем стрики и недельный таргет"""
    try:
        from services.database import get_today_log, get_conn
        from datetime import date, timedelta
        yesterday = (date.today() - timedelta(days=1)).isoformat()

        conn = get_conn()
        # Проверяем вчерашний день — если нет записи об отсутствии мастурбации, стрик обнуляется
        yesterday_log = conn.execute(
            "SELECT actions FROM daily_logs WHERE user_id=? AND log_date=?",
            (user_id, yesterday)
        ).fetchone()
        conn.close()

        if yesterday_log:
            import json
            actions = json.loads(yesterday_log["actions"] or "{}")
            if "no_masturbation" not in actions and "masturbation" not in actions:
                # День не был зафиксирован — предупреждаем
                await send_clean(
                    bot,
                    "⚠️ Вчера ты не зафиксировал воздержание.\n"
                    "Зайди и подтверди: /add → без мастурбации\n"
                    "Или признай срыв честно — это важнее цифр.",
                    user_id=user_id,
                )

        # Обновляем неделю (раз в 7 дней увеличиваем таргет)
        user = get_user(user_id)
        if user:
            from datetime import date
            created = date.fromisoformat(user.get("created_at", date.today().isoformat())[:10])
            days_passed = (date.today() - created).days
            new_week = days_passed // 7 + 1
            if new_week != user.get("week_number", 1):
                from services.database import update_user
                update_user(user_id, week_number=new_week)
                new_target = 100 + (new_week - 1) * 10
                await send_clean(
                    bot,
                    f"📈 *Неделя {new_week}!* Твой дневной таргет вырос до *{new_target} баллов*.\n"
                    f"Ты растёшь. Система растёт вместе с тобой. 💪",
                    user_id=user_id,
                )

    except Exception as e:
        logger.error(f"Midnight reset error: {e}")


# ──────────────────────────────────────────────
# ГЛАВНЫЙ ПЛАНИРОВЩИК
# ──────────────────────────────────────────────

async def scheduler_loop(bot: Bot):
    """Основной цикл планировщика"""
    init_db()
    user_id = YOUR_TELEGRAM_ID

    while True:
        try:
            now = datetime.now()
            hour = now.hour
            minute = now.minute

            # Утренний чек-ин: в 8:00
            if hour == 8 and minute == 0:
                await send_morning_checkin(bot, user_id)
                await asyncio.sleep(70)
                continue

            # Рандомный дневной пинг: случайная минута между 12 и 17
            if hour in [12, 13, 14, 15, 16] and minute == random.randint(0, 59):
                # Только 1 раз в диапазоне (простой флаг через файл)
                flag_key = f"/tmp/daytime_ping_{date.today()}"
                try:
                    with open(flag_key, "x"):
                        await send_daytime_ping(bot, user_id)
                except FileExistsError:
                    pass
                await asyncio.sleep(70)
                continue

            # Рандомная цитата Карнеги: 10:00–11:00 или 15:00–16:00
            if hour in [10, 15] and minute == 30:
                if random.random() < 0.6:  # 60% шанс
                    await send_random_carnegie(bot, user_id)
                await asyncio.sleep(70)
                continue

            # Вечерний чек-ин: 21:00
            if hour == 21 and minute == 0:
                await send_evening_checkin(bot, user_id)
                await asyncio.sleep(70)
                continue

            # Полуночный сброс: 00:01
            if hour == 0 and minute == 1:
                await midnight_reset(bot, user_id)
                await asyncio.sleep(70)
                continue

        except Exception as e:
            logger.error(f"Scheduler loop error: {e}")

        await asyncio.sleep(50)  # Проверяем каждые 50 секунд


async def start_scheduler(bot: Bot):
    """Запускаем планировщик как фоновую задачу"""
    asyncio.create_task(scheduler_loop(bot))
    logger.info("Scheduler started")
