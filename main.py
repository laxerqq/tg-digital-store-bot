#!/usr/bin/env python3
"""
Telegram-бот магазин цифровых товаров с автовыдачей.
Стек: Python 3.10+, aiogram 3.x, aiosqlite, python-dotenv.
"""

import asyncio
import logging
import sys
from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties

from config import BOT_TOKEN
from database.db import init_db, close_db, set_bot_instance as set_db_bot
from handlers import user, admin, payment
from handlers.scheduler import set_bot_instance as set_scheduler_bot, start_scheduler, stop_scheduler, clear_bot_instance as clear_scheduler_bot
from middlewares.clean_chat import CleanChatMiddleware

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("bot.log", encoding="utf-8")
    ]
)
logger = logging.getLogger(__name__)


async def on_startup(dispatcher: Dispatcher, bot: Bot):
    """Действия при запуске бота."""
    logger.info("Инициализация базы данных...")
    await init_db()
    logger.info("База данных готова")

    # Передаем экземпляр бота в модули БД и планировщика для уведомлений
    set_db_bot(bot)
    set_scheduler_bot(bot)

    # Запускаем фоновый планировщик напоминаний
    await start_scheduler()
    logger.info("Фоновый планировщик запущен")

    # Проверяем бота
    me = await bot.get_me()
    logger.info(f"Бот запущен: @{me.username} ({me.first_name})")


async def on_shutdown(dispatcher: Dispatcher, bot: Bot):
    """Действия при остановке бота."""
    logger.info("Остановка бота...")
    await stop_scheduler()
    # Очищаем глобальные ссылки на бота
    set_db_bot(None)
    clear_scheduler_bot(None)
    logger.info("Фоновый планировщик остановлен")
    await close_db()
    logger.info("Соединение с БД закрыто")


async def main():
    """Главная функция запуска бота."""
    # Создаем бота с настройками по умолчанию
    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )

    # Создаем диспетчер
    dp = Dispatcher()

    # Регистрируем outer middleware для автоудаления сообщений пользователей (Clean Chat UI)
    dp.message.outer_middleware(CleanChatMiddleware())

    # Регистрируем роутеры (порядок важен для приоритета)
    # user.router ДОЛЖЕН быть первым, чтобы /start и кнопки "Главное меню" перехватывались в первую очередь
    dp.include_router(user.router)
    dp.include_router(admin.router)
    dp.include_router(payment.router)

    # Регистрируем startup/shutdown
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    # Запускаем polling
    logger.info("Запуск polling...")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    except Exception as e:
        logger.error(f"Ошибка при запуске: {e}")
        raise
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Бот остановлен пользователем")
    except Exception as e:
        logger.error(f"Критическая ошибка: {e}")
        sys.exit(1)