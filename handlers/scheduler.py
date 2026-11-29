"""
Фоновый планировщик для напоминаний о брошенных оплатах и обработки outbox уведомлений.
Проверяет ожидающие платежи каждую минуту и ставит напоминания в outbox.
Также обрабатывает очередь исходящих уведомлений (waitlist, low_stock, payment_reminder).
"""
import asyncio
import logging
from typing import Optional
from aiogram.exceptions import TelegramForbiddenError

from database.db import (
    get_pending_payments_for_reminder,
    mark_pending_payment_reminded,
    delete_pending_payment,
    get_product,
    enqueue_notification,
    process_notification_outbox
)
from config import ADMIN_IDS

logger = logging.getLogger(__name__)

# Глобальная ссылка на бота (устанавливается в main.py)
_bot_instance = None
_scheduler_task = None
_scheduler_running = False


def set_bot_instance(bot):
    """Установить экземпляр бота для отправки уведомлений."""
    global _bot_instance
    _bot_instance = bot


def clear_bot_instance():
    """Очистить ссылку на бота (при shutdown)."""
    global _bot_instance
    _bot_instance = None


async def _check_pending_payments():
    """Проверить ожидаемые платежи и поставить напоминания в outbox."""
    if not _bot_instance:
        return

    try:
        # Получаем платежи старше 15 минут, для которых не отправлено напоминание
        pending = await get_pending_payments_for_reminder(minutes=15)

        for payment in pending:
            pending_id = payment["id"]
            user_tg_id = payment["tg_id"]
            product_id = payment["product_id"]
            product_name = payment.get("product_name", "Товар")

            # Проверим, что товар всё ещё доступен (если product_id указан)
            if product_id is not None:
                product = await get_product(product_id)
                if not product or not product.get("is_active"):
                    # Товар удален или неактивен — удаляем pending payment
                    await delete_pending_payment(payment["user_id"], product_id, payment.get("invoice_payload"))
                    continue

            # Ставим напоминание в outbox (гарантирует доставку и exactly-once)
            await enqueue_notification("payment_reminder", {
                "user_tg_id": user_tg_id,
                "product_name": product_name,
                "product_id": product_id
            })

            # Помечаем, что напоминание поставлено в очередь
            await mark_pending_payment_reminded(pending_id)
            logger.info(f"Enqueued payment reminder for user {user_tg_id} (product {product_id})")

    except Exception as e:
        logger.error(f"Error in payment reminder check: {e}")


async def _scheduler_loop():
    """Основной цикл планировщика."""
    global _scheduler_running
    _scheduler_running = True
    logger.info("Payment reminder scheduler started")

    while _scheduler_running:
        try:
            # 1. Проверяем брошенные платежи и ставим напоминания в outbox
            await _check_pending_payments()
        except Exception as e:
            logger.error(f"Scheduler loop error (check_pending): {e}")

        try:
            # 2. Обрабатываем outbox очередь (waitlist, low_stock, payment_reminder)
            result = await process_notification_outbox(batch_size=50)
            if result.get("sent", 0) > 0 or result.get("failed", 0) > 0:
                logger.info(f"Outbox processed: sent={result.get('sent', 0)}, failed={result.get('failed', 0)}")
        except Exception as e:
            logger.error(f"Scheduler loop error (process_outbox): {e}")

        # Ждем 60 секунд до следующей проверки
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Scheduler sleep error: {e}")
            await asyncio.sleep(60)

    logger.info("Payment reminder scheduler stopped")


async def start_scheduler():
    """Запустить планировщик в фоне."""
    global _scheduler_task, _scheduler_running
    if _scheduler_task is None or _scheduler_task.done():
        _scheduler_running = True
        _scheduler_task = asyncio.create_task(_scheduler_loop())
        return _scheduler_task
    return None


async def stop_scheduler():
    """Остановить планировщик."""
    global _scheduler_task, _scheduler_running
    _scheduler_running = False
    if _scheduler_task and not _scheduler_task.done():
        _scheduler_task.cancel()
        try:
            await _scheduler_task
        except asyncio.CancelledError:
            pass
        _scheduler_task = None