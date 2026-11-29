"""
Универсальные утилиты для безопасной работы с сообщениями.
Решает проблему: edit_text не работает для сообщений с фото.
"""
import logging
from aiogram import types
from aiogram.exceptions import TelegramBadRequest

logger = logging.getLogger(__name__)


async def safe_edit_or_answer(
    callback: types.CallbackQuery,
    text: str,
    reply_markup=None,
    parse_mode: str = "HTML"
) -> types.Message:
    """
    Безопасно обновить сообщение: пробует edit_text, если не получается (фото/видео) —
    удаляет старое и отправляет новое.

    Args:
        callback: CallbackQuery от нажатия кнопки
        text: Текст нового сообщения
        reply_markup: Клавиатура
        parse_mode: Режим парсинга

    Returns:
        Новое сообщение (types.Message)
    """
    message = callback.message

    # Если сообщения нет (уже удалено) — просто отправляем новое
    if message is None:
        return await callback.message.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)

    try:
        # Пробуем отредактировать текст
        await message.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
        return message
    except TelegramBadRequest as e:
        # Если ошибка "there is no text in the message to edit" — значит сообщение с фото/видео
        if "there is no text in the message to edit" in str(e).lower() or message.photo or message.video:
            try:
                await message.delete()
            except Exception:
                pass  # Игнорируем ошибки удаления
            return await callback.message.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)
        # Другие ошибки TelegramBadRequest пробрасываем дальше
        raise
    except Exception as e:
        logger.warning(f"safe_edit_or_answer: unexpected error: {e}")
        # На всякий случай пробуем удалить и отправить новое
        try:
            await message.delete()
        except Exception:
            pass
        return await callback.message.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)


async def safe_edit_caption_or_answer(
    callback: types.CallbackQuery,
    caption: str,
    reply_markup=None,
    parse_mode: str = "HTML"
) -> types.Message:
    """
    Безопасно обновить подпись к медиа: пробует edit_caption, если не получается —
    удаляет старое и отправляет новое текстовое сообщение.
    """
    message = callback.message

    if message is None:
        return await callback.message.answer(caption, reply_markup=reply_markup, parse_mode=parse_mode)

    try:
        await message.edit_caption(caption=caption, reply_markup=reply_markup, parse_mode=parse_mode)
        return message
    except TelegramBadRequest as e:
        if "there is no caption in the message to edit" in str(e).lower() or not (message.photo or message.video):
            try:
                await message.delete()
            except Exception:
                pass
            return await callback.message.answer(caption, reply_markup=reply_markup, parse_mode=parse_mode)
        raise
    except Exception as e:
        logger.warning(f"safe_edit_caption_or_answer: unexpected error: {e}")
        try:
            await message.delete()
        except Exception:
            pass
        return await callback.message.answer(caption, reply_markup=reply_markup, parse_mode=parse_mode)


async def safe_answer_callback(callback: types.CallbackQuery, text: str = None, show_alert: bool = False):
    """Безопасный ответ на callback, подавляет ошибку 'query is too old'."""
    try:
        await callback.answer(text, show_alert=show_alert)
    except TelegramBadRequest as e:
        if "query is too old" not in str(e).lower():
            raise