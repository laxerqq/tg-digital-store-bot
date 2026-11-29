"""
Outer middleware for auto-deleting user messages after processing.
Ensures clean chat UI by removing user commands and inputs.
"""
import logging
from typing import Callable, Dict, Any, Awaitable

from aiogram import BaseMiddleware
from aiogram.types import Message

logger = logging.getLogger(__name__)


class CleanChatMiddleware(BaseMiddleware):
    """
    Outer middleware that deletes user messages after handler processing.

    Runs AFTER the handler completes, so FSM state and file uploads
    (like .txt key files) are processed before deletion.
    """

    async def __call__(
        self,
        handler: Callable[[Message, Dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: Dict[str, Any]
    ) -> Any:
        # First, let the handler process the message (handles FSM, file downloads, etc.)
        result = await handler(event, data)

        # Then delete the user's message to keep chat clean
        # Only delete messages from users (not channel posts, etc.)
        if event.from_user:
            try:
                await event.delete()
            except Exception:
                # Ignore any deletion errors (message already deleted, no rights, etc.)
                pass

        return result