import os
from pathlib import Path
from dotenv import load_dotenv

# Загружаем переменные окружения из .env
load_dotenv()

# Путь к корневой директории проекта
BASE_DIR = Path(__file__).parent

# Токен бота (получить у @BotFather)
BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN не найден в .env файле")

# ID администраторов (через запятую)
ADMIN_IDS_STR = os.getenv("ADMIN_IDS", "")
ADMIN_IDS = [int(x.strip()) for x in ADMIN_IDS_STR.split(",") if x.strip().isdigit()]

# Валюта магазина
CURRENCY = os.getenv("CURRENCY", "₽")

# Путь к базе данных
DATABASE_PATH = os.getenv("DATABASE_PATH", BASE_DIR / "database" / "shop.db")

# Настройки реферальной системы
REFERRAL_BONUS = float(os.getenv("REFERRAL_BONUS", "10"))  # бонус за реферала
REFERRAL_PERCENT = float(os.getenv("REFERRAL_PERCENT", "5"))  # процент от покупки реферала

# Настройки пагинация
ITEMS_PER_PAGE = int(os.getenv("ITEMS_PER_PAGE", "5"))

# Telegram Stars provider token (пустой для Stars)
STARS_PROVIDER_TOKEN = ""  # Для Telegram Stars не нужен