"""
AI Сервис — умный роутинг между бесплатными API
Groq → OpenRouter → HuggingFace
Бот сам решает, нужен ли ИИ
"""
import logging
import aiohttp
import json
from datetime import date

from config import (
    GROQ_API_KEY, OPENROUTER_API_KEY, HF_API_KEY,
    AI_DAILY_LIMIT, AI_PRIORITY_RESERVE
)
from services.database import get_ai_usage_today, increment_ai_usage

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# УМНЫЙ РОУТЕР: нужен ли ИИ вообще?
# ──────────────────────────────────────────────

class AIDecisionEngine:
    """
    Решает, нужно ли обращаться к ИИ или можно обойтись правилами.
    Экономим лимиты для важных моментов.
    """

    CRISIS_KEYWORDS = [
        "всё плохо", "всё бросить", "бросаю", "не могу", "ненавижу себя",
        "зачем вообще", "опустились руки", "депрессия", "хочу поговорить",
        "поговори со мной", "плохо на душе", "сорвался", "слаб", "нет смысла"
    ]

    ADVICE_KEYWORDS = [
        "как мне", "что делать", "посоветуй", "помоги", "объясни",
        "не знаю как", "подскажи", "plan", "стратегия"
    ]

    SIMPLE_RULE_KEYWORDS = [
        "балл", "очки", "стрик", "статистика", "цели", "привет",
        "добавь", "записал", "сделал", "поел", "лёг спать"
    ]

    def should_use_ai(self, user_id: int, text: str, context: dict) -> tuple[bool, str]:
        """
        Возвращает (нужен_ли_ии, причина)
        """
        text_lower = text.lower()
        used_today = get_ai_usage_today(user_id)
        remaining = AI_DAILY_LIMIT - used_today
        crisis_reserve = AI_PRIORITY_RESERVE

        # 1. Критическое состояние — всегда зовём ИИ (если есть хоть reserve)
        if any(kw in text_lower for kw in self.CRISIS_KEYWORDS):
            if remaining > 0:
                return True, "crisis"
            else:
                return False, "no_limit_crisis"

        # 2. Простые команды — правила справятся
        if any(kw in text_lower for kw in self.SIMPLE_RULE_KEYWORDS):
            return False, "simple_rule"

        # 3. Балл ниже 40% от таргета — ИИ мотивирует (но не трать кризисный резерв)
        if context.get("score_ratio", 1.0) < 0.4 and remaining > crisis_reserve:
            return True, "low_score"

        # 4. Запрос совета — ИИ
        if any(kw in text_lower for kw in self.ADVICE_KEYWORDS):
            if remaining > crisis_reserve:
                return True, "advice_request"
            else:
                return False, "saving_for_crisis"

        # 5. Вечерний итог дня (конец дня) — ИИ для анализа
        if context.get("is_evening_checkin") and remaining > crisis_reserve:
            return True, "evening_analysis"

        # 6. Больше 3 дней падающего тренда — предупреждение
        if context.get("declining_days", 0) >= 3 and remaining > crisis_reserve:
            return True, "declining_trend"

        return False, "not_needed"


decision_engine = AIDecisionEngine()


# ──────────────────────────────────────────────
# GROQ (основной — самый быстрый и щедрый)
# ──────────────────────────────────────────────

async def _call_groq(messages: list, max_tokens: int = 400) -> str | None:
    if not GROQ_API_KEY:
        return None
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "llama-3.1-8b-instant",
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.85,
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data["choices"][0]["message"]["content"].strip()
                else:
                    body = await resp.text()
                    logger.warning(f"Groq error: {resp.status} — {body[:200]}")
                    return None
    except Exception as e:
        logger.error(f"Groq exception: {e}")
        return None


# ──────────────────────────────────────────────
# OPENROUTER (резерв 1)
# ──────────────────────────────────────────────

async def _call_openrouter(messages: list, max_tokens: int = 400) -> str | None:
    if not OPENROUTER_API_KEY:
        return None
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://lifecoach-bot.local",
    }
    payload = {
        "model": "mistralai/mistral-7b-instruct:free",
        "messages": messages,
        "max_tokens": max_tokens,
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=25)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data["choices"][0]["message"]["content"].strip()
                else:
                    logger.warning(f"OpenRouter error: {resp.status}")
                    return None
    except Exception as e:
        logger.error(f"OpenRouter exception: {e}")
        return None


# ──────────────────────────────────────────────
# HUGGINGFACE (резерв 2)
# ──────────────────────────────────────────────

async def _call_huggingface(prompt: str, max_tokens: int = 300) -> str | None:
    if not HF_API_KEY:
        return None
    url = "https://api-inference.huggingface.co/models/mistralai/Mistral-7B-Instruct-v0.2"
    headers = {"Authorization": f"Bearer {HF_API_KEY}"}
    payload = {
        "inputs": prompt,
        "parameters": {"max_new_tokens": max_tokens, "temperature": 0.85}
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, headers=headers, json=payload, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if isinstance(data, list):
                        text = data[0].get("generated_text", "")
                        # Убираем эхо промпта
                        if prompt in text:
                            text = text.replace(prompt, "").strip()
                        return text[:600]
                    return None
                else:
                    logger.warning(f"HuggingFace error: {resp.status}")
                    return None
    except Exception as e:
        logger.error(f"HuggingFace exception: {e}")
        return None


# ──────────────────────────────────────────────
# ГЛАВНАЯ ФУНКЦИЯ
# ──────────────────────────────────────────────

SYSTEM_PROMPT = """Ты — персональный коуч и наставник по имени Архитектор. 
Ты помогаешь молодому человеку достичь своих целей: заработок 500 000 руб/мес, переезд в Москву, сдача ЕГЭ, развитие блога.
Ты знаешь, что мужская энергия и воздержание — основа продуктивности.
Ты говоришь честно, без сюсюканья, но с уважением. 
Иногда строго, иногда как друг, иногда с юмором — по ситуации.
Используй принципы Карнеги, стоицизм, психологию мотивации.
Отвечай на русском. Коротко и по делу — максимум 4-5 предложений.
Не давай банальных советов. Говори конкретно."""


async def ask_ai(
    user_id: int,
    user_message: str,
    context: dict = None,
    reason: str = "general",
    max_tokens: int = 400
) -> str:
    """
    Основная функция обращения к ИИ.
    Автоматически пробует Groq → OpenRouter → HuggingFace
    """
    used = get_ai_usage_today(user_id)
    if used >= AI_DAILY_LIMIT:
        return _fallback_response(reason, context)

    # Формируем контекст для ИИ
    ctx_text = ""
    if context:
        ctx_text = f"\n\nКонтекст о пользователе: {json.dumps(context, ensure_ascii=False)}"

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT + ctx_text},
        {"role": "user", "content": user_message}
    ]

    # Пробуем по очереди
    result = await _call_groq(messages, max_tokens)
    if not result:
        result = await _call_openrouter(messages, max_tokens)
    if not result:
        prompt = f"[INST]{SYSTEM_PROMPT}\n\nПользователь: {user_message}\n\nОтвет:[/INST]"
        result = await _call_huggingface(prompt, max_tokens)

    if result:
        increment_ai_usage(user_id)
        remaining = AI_DAILY_LIMIT - used - 1
        if remaining <= 1:
            result += f"\n\n_(осталось {remaining} ИИ-обращений сегодня)_"
        return result
    else:
        return _fallback_response(reason, context)


def _fallback_response(reason: str, context: dict = None) -> str:
    """Умные ответы без ИИ на основе правил"""
    score_ratio = context.get("score_ratio", 0.5) if context else 0.5
    streak = context.get("no_mast_streak", 0) if context else 0

    if reason == "crisis":
        return (
            "🆘 Слышу тебя. Прямо сейчас: 5 глубоких вдохов, встань с места, выйди на улицу на 10 минут.\n\n"
            "Это не слабость — это человеческое. Каждый великий человек падал. "
            "Разница в том, что они вставали.\n\n"
            "Сделай одно маленькое дело прямо сейчас. Один стакан воды. Одно отжимание. Один шаг."
        )
    elif reason == "low_score" or score_ratio < 0.4:
        return (
            "⚡ День пока не идёт, но он ещё не закончен.\n"
            "Выбери ОДНО действие прямо сейчас: подтянись 10 раз, открой ЕГЭ на 20 минут, или выйди на улицу.\n"
            "Один поступок меняет весь день."
        )
    elif reason == "evening_analysis":
        return (
            "🌙 Анализирую твой день по шаблону.\n"
            "Главное — ты здесь, ты не сдался, ты двигаешься.\n"
            "Завтра поставь 3 конкретные задачи с утра и выполни их до 12:00."
        )
    else:
        return (
            "💡 ИИ-лимиты исчерпаны на сегодня — экономлю для важного.\n"
            "Но вот правило: сделай прямо сейчас что-то из списка действий. "
            "Даже 1 подтягивание лучше нуля."
        )
