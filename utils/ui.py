"""
UI helpers for Clean Chat mode.
Provides functions to send menus while keeping chat clean (single active menu).
"""
import logging
from typing import Optional

from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup

from database.db import (
    get_user_by_tg_id,
    get_last_menu_msg_id,
    set_last_menu_msg_id,
    clear_last_menu_msg_id,
)

logger = logging.getLogger(__name__)


async def send_clean_menu(
    bot: Bot,
    chat_id: int,
    user_id: int,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    parse_mode: str = "HTML"
):
    """
    Send a clean menu message, deleting the previous menu.

    This is the core function for Single-Window / Clean Chat UI.
    It ensures only one active menu exists in the chat at any time.

    Args:
        bot: Bot instance
        chat_id: Chat ID (usually same as user_id for private chats)
        user_id: Internal user ID (from users table)
        text: Message text
        reply_markup: Optional inline keyboard
        parse_mode: Parse mode (default HTML)

    Returns:
        The sent Message object
    """
    # Get previous menu message ID
    old_msg_id = await get_last_menu_msg_id(user_id)

    # Delete previous menu if exists
    if old_msg_id:
        try:
            await bot.delete_message(chat_id, old_msg_id)
        except Exception:
            # Ignore errors (message already deleted, no rights, etc.)
            pass

    # Send new menu
    sent = await bot.send_message(
        chat_id,
        text,
        reply_markup=reply_markup,
        parse_mode=parse_mode
    )

    # Save new menu message ID
    await set_last_menu_msg_id(user_id, sent.message_id)

    return sent


async def send_key_message(
    bot: Bot,
    chat_id: int,
    user_id: int,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    parse_mode: str = "HTML"
):
    """
    Send a message with a purchased key/receipt WITHOUT updating last_menu_msg_id.

    This ensures the key message stays in chat even when user returns to main menu.
    The previous menu (tracked by last_menu_msg_id) will be deleted instead.

    Args:
        bot: Bot instance
        chat_id: Chat ID
        user_id: Internal user ID
        text: Message text (with key)
        reply_markup: Optional inline keyboard (should include "Main Menu" button)
        parse_mode: Parse mode

    Returns:
        The sent Message object
    """
    # Do NOT delete previous menu, do NOT update last_menu_msg_id
    # Just send the key message
    sent = await bot.send_message(
        chat_id,
        text,
        reply_markup=reply_markup,
        parse_mode=parse_mode
    )

    # Explicitly clear last_menu_msg_id so key message won't be deleted on next menu
    # Actually, we keep the old last_menu_msg_id so the previous menu gets deleted
    # when user presses "Main Menu" from the key message.
    # The key message itself is not tracked, so it stays.

    return sent


async def update_menu_in_place(
    bot: Bot,
    chat_id: int,
    user_id: int,
    message_id: int,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    parse_mode: str = "HTML"
) -> bool:
    """
    Update an existing menu message in place (edit_text).
    Updates last_menu_msg_id to the message_id (should be same).

    Returns True if edit succeeded, False if message not found/can't edit.
    """
    try:
        await bot.edit_message_text(
            text=text,
            chat_id=chat_id,
            message_id=message_id,
            reply_markup=reply_markup,
            parse_mode=parse_mode
        )
        # Ensure last_menu_msg_id is set (it should already be this message_id)
        await set_last_menu_msg_id(user_id, message_id)
        return True
    except Exception:
        return False