"""
Сервис баллов, уровней персонажа и аналитики
"""
from config import POINTS, CHARACTER_LEVELS, DAILY_TARGET_START, WEEKLY_TARGET_INCREASE, MOOD_GREEN, MOOD_YELLOW
from services.database import (
    get_today_log, get_user, get_week_stats, get_streaks,
    add_points as db_add_points, update_streak, reset_streak, get_pattern_analysis
)


def get_character_level(total_points: float) -> tuple[str, str]:
    """Возвращает (название уровня, описание)"""
    level_name = CHARACTER_LEVELS[0][1]
    level_desc = CHARACTER_LEVELS[0][2]
    for threshold, name, desc in CHARACTER_LEVELS:
        if total_points >= threshold:
            level_name = name
            level_desc = desc
    return level_name, level_desc


def get_next_level_info(total_points: float) -> dict:
    """Инфо о следующем уровне"""
    for i, (threshold, name, desc) in enumerate(CHARACTER_LEVELS):
        if total_points < threshold:
            prev_threshold = CHARACTER_LEVELS[i-1][0] if i > 0 else 0
            needed = threshold - total_points
            diff = threshold - prev_threshold
            progress = (total_points - prev_threshold) / diff * 100 if diff > 0 else 0
            return {"name": name, "needed": needed, "progress": round(progress, 1)}
    return {"name": "MAX", "needed": 0, "progress": 100}


def get_day_status(points: float, target: float) -> tuple[str, str]:
    """Возвращает (эмодзи, описание) для дня"""
    ratio = points / target if target > 0 else 0
    if ratio >= MOOD_GREEN:
        return "🟢", "Отличный день"
    elif ratio >= MOOD_YELLOW:
        return "🟡", "Средний день"
    else:
        return "🔴", "Слабый день"


def record_action(user_id: int, action_key: str, value: float = 1) -> dict:
    """
    Записываем действие, возвращаем результат с реакцией
    """
    if action_key not in POINTS:
        return {"error": f"Действие '{action_key}' не найдено"}

    point_value = POINTS[action_key]
    earned = point_value * value if action_key in ["pullup", "pushup", "money_earned"] else point_value

    db_add_points(user_id, action_key, earned, value)

    # Обновляем стрики
    streak_map = {
        "no_masturbation": "no_masturbation",
        "no_junk_food": "no_junk_food",
        "ege_study_30min": "ege_study",
        "ege_study_60min": "ege_study",
        "workout_done": "workout",
    }
    if action_key in streak_map:
        update_streak(user_id, streak_map[action_key])

    if action_key == "masturbation":
        reset_streak(user_id, "no_masturbation")

    log = get_today_log(user_id)
    user = get_user(user_id)
    streaks = get_streaks(user_id)

    ratio = log["points"] / log["target"] if log["target"] > 0 else 0
    status_emoji, status_text = get_day_status(log["points"], log["target"])

    # Реакция на действие
    reaction = _get_action_reaction(action_key, earned, value, streaks)

    return {
        "earned": earned,
        "total_today": log["points"],
        "target": log["target"],
        "ratio": ratio,
        "status_emoji": status_emoji,
        "status_text": status_text,
        "reaction": reaction,
        "no_mast_streak": streaks.get("no_masturbation", 0),
    }


def _get_action_reaction(action_key: str, earned: float, value: float, streaks: dict) -> str:
    streak_no_mast = streaks.get("no_masturbation", 0)

    reactions = {
        "no_masturbation": [
            f"🔥 День {streak_no_mast} без слива энергии! +{earned} баллов. Это сила.",
            f"⚡ Стрик: {streak_no_mast} дней! Энергия копится. Направь её в дело.",
        ],
        "masturbation": [
            "😔 Срыв. Но это не конец. Проанализируй что привело к этому — и сделай план на 48 часов.",
            "💪 Упал — вставай. Стрик обнулился, но ты не обнулился. Завтра новый старт.",
        ],
        "ege_study_60min": [
            "📚 60 минут ЕГЭ! +25 баллов. Москва становится ближе с каждым занятием.",
        ],
        "ege_study_30min": [
            "📖 30 минут ЕГЭ зачтено. +10 баллов. Ещё 30 — и двойной бонус.",
        ],
        "cold_shower": [
            "🥶→🔥 Холодный душ! Это то, что отличает тебя от большинства.",
        ],
        "wake_without_phone": [
            "☀️ Утро без телефона — это мощь. Ты начал день как хозяин, не как раб.",
        ],
        "blog_post_published": [
            "🚀 Пост опубликован! +30 баллов. Каждый пост — кирпич в фундамент твоего дохода.",
        ],
        "workout_done": [
            "💪 Тренировка выполнена! Тело — это твой первый бизнес.",
        ],
        "meditation_3min": [
            "🧘 3 минуты тишины. Мозг перезагружен. Лучшие решения приходят в покое.",
        ],
        "goals_written": [
            "🎯 Цели записаны. Мозг теперь работает на тебя, даже пока спишь.",
        ],
        "meaningful_conversation": [
            "🤝 Настоящий разговор = инвестиция в людей вокруг тебя.",
        ],
    }

    if action_key in reactions:
        import random
        return random.choice(reactions[action_key])

    if earned > 0:
        return f"✅ +{round(earned, 1)} баллов записано!"
    else:
        return f"📝 {round(abs(earned), 1)} баллов снято. Анализируй и возвращайся."


def get_full_status(user_id: int) -> dict:
    """Полный статус пользователя для отображения"""
    log = get_today_log(user_id)
    user = get_user(user_id)
    streaks = get_streaks(user_id)
    week_stats = get_week_stats(user_id)
    patterns = get_pattern_analysis(user_id)

    total = user.get("total_points", 0) if user else 0
    level_name, level_desc = get_character_level(total)
    next_level = get_next_level_info(total)
    status_emoji, status_text = get_day_status(log["points"], log["target"])

    # Тренд (сравниваем с вчера)
    trend = "→"
    if len(week_stats) >= 2:
        today_ratio = week_stats[0]["points"] / week_stats[0]["target"] if week_stats[0]["target"] else 0
        yest_ratio = week_stats[1]["points"] / week_stats[1]["target"] if week_stats[1]["target"] else 0
        if today_ratio > yest_ratio + 0.1:
            trend = "📈"
        elif today_ratio < yest_ratio - 0.1:
            trend = "📉"

    # Дней падения подряд
    declining_days = 0
    for stat in week_stats:
        ratio = stat["points"] / stat["target"] if stat["target"] else 0
        if ratio < 0.5:
            declining_days += 1
        else:
            break

    return {
        "points_today": round(log["points"], 1),
        "target_today": log["target"],
        "ratio": log["points"] / log["target"] if log["target"] else 0,
        "status_emoji": status_emoji,
        "status_text": status_text,
        "trend": trend,
        "level_name": level_name,
        "level_desc": level_desc,
        "next_level": next_level,
        "total_points": round(total, 1),
        "no_mast_streak": streaks.get("no_masturbation", 0),
        "best_no_mast": streaks.get("best_no_mast", 0),
        "ege_streak": streaks.get("ege_study", 0),
        "workout_streak": streaks.get("workout", 0),
        "week_stats": week_stats,
        "patterns": patterns,
        "declining_days": declining_days,
    }


def generate_weekly_report(user_id: int) -> str:
    """Текстовый недельный отчёт"""
    status = get_full_status(user_id)
    stats = status["week_stats"]

    if not stats:
        return "Пока недостаточно данных для отчёта. Продолжай отмечать действия!"

    total_week = sum(s["points"] for s in stats)
    avg_day = total_week / len(stats)
    green_days = sum(1 for s in stats if s["points"] / s["target"] >= 0.75 if s["target"])
    patterns = status["patterns"]

    report = f"""📊 *НЕДЕЛЬНЫЙ ОТЧЁТ*

🎮 Уровень: {status['level_name']}
⭐ Всего баллов: {status['total_points']}
🔥 Стрик воздержания: {status['no_mast_streak']} дней

📅 За неделю:
• Среднедневной балл: {round(avg_day, 1)}
• Зелёных дней (75%+): {green_days}/{len(stats)}
• Лучший показатель: {round(max(s['points'] for s in stats), 1)}

"""
    if patterns.get("risky_days"):
        report += f"⚠️ *Твои проблемные дни:* {', '.join(patterns['risky_days'])}\n"
        report += "Поставь на эти дни дополнительные триггеры!\n\n"

    if status["no_mast_streak"] >= 7:
        report += "🏆 НЕДЕЛЯ ВОЗДЕРЖАНИЯ! Это уже реальная сила.\n"
    elif status["no_mast_streak"] >= 3:
        report += f"💪 {status['no_mast_streak']} дней стрика — продолжай!\n"

    report += "\n_Следующая неделя: таргет вырастет на 10 баллов._"
    return report
