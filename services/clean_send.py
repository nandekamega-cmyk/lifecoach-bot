"""
Утилита чистой отправки — удаляет предыдущее сообщение бота перед новым.
"""
import logging
from aiogram import Bot
from aiogram.types import Message, InlineKeyboardMarkup
from aiogram.exceptions import TelegramBadRequest

from services.database import get_user, update_user

logger = logging.getLogger(__name__)


async def delete_last_bot_msg(bot: Bot, user_id: int):
    """Удаляем последнее сообщение бота если оно есть"""
    user = get_user(user_id)
    if not user:
        return
    last_id = user.get("last_bot_msg_id")
    if last_id:
        try:
            await bot.delete_message(chat_id=user_id, message_id=last_id)
        except Exception:
            pass  # уже удалено или слишком старое


async def send_clean(
    msg_or_bot,
    text: str,
    user_id: int = None,
    reply_markup=None,
    parse_mode: str = "Markdown",
) -> Message:
    """
    Из хендлера (msg): await send_clean(msg, text, reply_markup=kb)
    Из планировщика (bot + user_id): await send_clean(bot, text, user_id=user_id, reply_markup=kb)
    """
    if isinstance(msg_or_bot, Bot):
        bot = msg_or_bot
        uid = user_id
        # Планировщик — отправляем новое сообщение
        await delete_last_bot_msg(bot, uid)
        sent = await bot.send_message(chat_id=uid, text=text, reply_markup=reply_markup, parse_mode=parse_mode)
        update_user(uid, last_bot_msg_id=sent.message_id)
        return sent
    else:
        # Message объект — пришло от пользователя, просто отвечаем
        msg: Message = msg_or_bot
        uid = msg.from_user.id if msg.from_user else msg.chat.id
        bot = msg.bot
        await delete_last_bot_msg(bot, uid)
        sent = await msg.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
        update_user(uid, last_bot_msg_id=sent.message_id)
        return sent


async def edit_clean(callback_msg: Message, text: str, reply_markup=None, parse_mode: str = "Markdown"):
    """
    Для callback-кнопок — редактируем текущее сообщение (не создаём новое).
    """
    try:
        await callback_msg.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
        uid = callback_msg.chat.id
        update_user(uid, last_bot_msg_id=callback_msg.message_id)
    except TelegramBadRequest as e:
        logger.debug(f"edit_clean failed: {e}")
