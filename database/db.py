import aiosqlite
import asyncio
import json
import logging
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Optional, List, Tuple, Any
from datetime import datetime

from aiogram.types import InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import DATABASE_PATH, REFERRAL_BONUS, REFERRAL_PERCENT, ADMIN_IDS

logger = logging.getLogger(__name__)

# Глобальная ссылка на бота для отправки уведомлений из БД (устанавливается в main.py)
_bot_instance = None

# Общий асинхронный Lock для сериализации транзакций (BEGIN IMMEDIATE)
# Предотвращает одновременные попытки начать транзакцию из разных корутин
_db_write_lock = asyncio.Lock()


def set_bot_instance(bot):
    """Установить экземпляр бота для отправки уведомлений из функций БД."""
    global _bot_instance
    _bot_instance = bot


async def _send_admin_alert(message: str):
    """Отправить уведомление всем администраторам."""
    if not _bot_instance or not ADMIN_IDS:
        return
    for admin_id in ADMIN_IDS:
        try:
            await _bot_instance.send_message(admin_id, message, parse_mode="HTML")
        except Exception as e:
            logger.warning(f"Failed to send admin alert to {admin_id}: {e}")


@asynccontextmanager
async def get_db_connection():
    """
    Создать новое соединение с БД с правильными настройками для конкурентного доступа.
    Используется как async context manager: async with get_db_connection() as db:
    """
    # Убеждаемся, что директория существует
    Path(DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)

    # timeout=30.0 — ждать до 30 сек, если БД заблокирована
    # isolation_level не указан — используем режим по умолчанию (поддерживает явные транзакции)
    db = await aiosqlite.connect(
        DATABASE_PATH,
        timeout=30.0,
    )
    db.row_factory = aiosqlite.Row

    try:
        # Включаем WAL режим для лучшей производительности и конкурентного доступа
        await db.execute("PRAGMA journal_mode=WAL")
        # synchronous=NORMAL — баланс между скоростью и безопасностью (fsync только в критических точках)
        await db.execute("PRAGMA synchronous=NORMAL")
        # busy_timeout=30000 мс (30 сек) — SQLite будет ждать снятия блокировки
        await db.execute("PRAGMA busy_timeout=30000")
        # foreign_keys=ON — включить проверку внешних ключей
        await db.execute("PRAGMA foreign_keys=ON")
        yield db
    finally:
        await db.close()


@asynccontextmanager
async def transaction():
    """
    Контекстный менеджер для транзакций.
    Создаёт новое соединение (БЕЗ isolation_level=None, чтобы работали явные транзакции),
    начинает BEGIN IMMEDIATE транзакцию, коммитит при успехе или роллбэчит при ошибке.
    """
    # Убеждаемся, что директория существует
    Path(DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)

    # Без isolation_level=None — используем режим по умолчанию для явных транзакций
    db = await aiosqlite.connect(
        DATABASE_PATH,
        timeout=30.0,
    )
    db.row_factory = aiosqlite.Row

    try:
        # Включаем WAL режим для лучшей производительности и конкурентного доступа
        await db.execute("PRAGMA journal_mode=WAL")
        # synchronous=NORMAL — баланс между скоростью и безопасностью (fsync только в критических точках)
        await db.execute("PRAGMA synchronous=NORMAL")
        # busy_timeout=30000 мс (30 сек) — SQLite будет ждать снятия блокировки
        await db.execute("PRAGMA busy_timeout=30000")
        # foreign_keys=ON — включить проверку внешних ключей
        await db.execute("PRAGMA foreign_keys=ON")

        # Сериализуем начало транзакции через общий Lock,
        # чтобы ни одна корутина не пыталась выполнить BEGIN IMMEDIATE одновременно
        async with _db_write_lock:
            await db.execute("BEGIN IMMEDIATE")
            yield db
            await db.commit()
    except Exception:
        await db.rollback()
        raise
    finally:
        await db.close()


async def init_db():
    """Инициализация таблиц базы данных."""
    async with get_db_connection() as db:
        # Таблица пользователей
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id INTEGER UNIQUE NOT NULL,
                username TEXT,
                first_name TEXT,
                balance REAL DEFAULT 0,
                referrer_id INTEGER,
                referrals_count INTEGER DEFAULT 0,
                total_earned REAL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_menu_msg_id INTEGER DEFAULT NULL,
                FOREIGN KEY (referrer_id) REFERENCES users(id)
            )
        """)

        # Таблица категорий
        await db.execute("""
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Таблица товаров
        await db.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                description TEXT,
                price REAL NOT NULL,
                image_file_id TEXT,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE CASCADE
            )
        """)

        # Таблица ключей/строк для автовыдачи
        await db.execute("""
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                is_sold BOOLEAN DEFAULT 0,
                sold_to INTEGER,
                sold_at TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
                FOREIGN KEY (sold_to) REFERENCES users(id)
            )
        """)

        # Таблица покупок
        await db.execute("""
            CREATE TABLE IF NOT EXISTS purchases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                item_id INTEGER,
                amount REAL NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (product_id) REFERENCES products(id),
                FOREIGN KEY (item_id) REFERENCES items(id)
            )
        """)

        # Таблица листа ожидания (waitlist) для уведомлений о появлении товара
        await db.execute("""
            CREATE TABLE IF NOT EXISTS waitlist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
                UNIQUE(user_id, product_id)
            )
        """)

        # Таблица ожидающих платежей для напоминаний о брошенных оплатах
        # product_id может быть NULL (например, для пополнения баланса, не привязанного к товару)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS pending_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                product_id INTEGER,
                payment_method TEXT NOT NULL,
                invoice_payload TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                reminder_sent INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        # Таблица исходящих уведомлений (outbox pattern) — гарантирует exactly-once delivery
        await db.execute("""
            CREATE TABLE IF NOT EXISTS notification_outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL,              -- 'waitlist', 'low_stock', 'payment_reminder'
                payload TEXT NOT NULL,           -- JSON с данными для отправки
                status TEXT DEFAULT 'pending',   -- 'pending', 'sent', 'failed'
                attempts INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                sent_at TIMESTAMP
            )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_notification_outbox_status ON notification_outbox(status)")

        # Добавляем колонку low_stock_alerted в products, если её нет (миграция)
        try:
            await db.execute("ALTER TABLE products ADD COLUMN low_stock_alerted INTEGER DEFAULT 0")
        except aiosqlite.OperationalError:
            # Колонка уже существует
            pass

        # Добавляем колонку last_menu_msg_id в users, если её нет (миграция)
        try:
            await db.execute("ALTER TABLE users ADD COLUMN last_menu_msg_id INTEGER DEFAULT NULL")
        except aiosqlite.OperationalError:
            # Колонка уже существует
            pass

        # Индексы для производительности
        await db.execute("CREATE INDEX IF NOT EXISTS idx_items_product_sold ON items(product_id, is_sold)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_purchases_user ON purchases(user_id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_products_category ON products(category_id)")

        await db.commit()
        logger.info("База данных инициализирована")


# ==================== USERS ====================

async def get_or_create_user(tg_id: int, username: str = None, first_name: str = None, referrer_tg_id: int = None) -> dict:
    """
    Получить или создать пользователя. Возвращает словарь с данными пользователя.
    Использует INSERT OR IGNORE для минимизации времени удержания блокировки БД.
    """
    # Сначала быстрая проверка без долгой транзакции (read-only connection)
    async with get_db_connection() as db:
        cursor = await db.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
        user = await cursor.fetchone()
        if user:
            # Обновляем username и first_name если изменились — короткая транзакция
            if username or first_name:
                async with transaction() as wdb:
                    await wdb.execute(
                        "UPDATE users SET username = COALESCE(?, username), first_name = COALESCE(?, first_name) WHERE tg_id = ?",
                        (username, first_name, tg_id)
                    )
            return dict(user)

    # Пользователя нет — создаём в короткой транзакции с INSERT OR IGNORE
    # Определяем реферера (read-only)
    referrer_id = None
    if referrer_tg_id and referrer_tg_id != tg_id:
        async with get_db_connection() as db:
            cursor = await db.execute("SELECT id FROM users WHERE tg_id = ?", (referrer_tg_id,))
            referrer = await cursor.fetchone()
            if referrer:
                referrer_id = referrer["id"]

    async with transaction() as db:
        # Пытаемся вставить — если уже существует (race condition), IGNORE пропустит
        cursor = await db.execute(
            "INSERT OR IGNORE INTO users (tg_id, username, first_name, referrer_id) VALUES (?, ?, ?, ?)",
            (tg_id, username, first_name, referrer_id)
        )

        if cursor.rowcount > 0:
            # Новый пользователь создан
            user_id = cursor.lastrowid
            # Начисляем рефбонус рефереру, если есть
            if referrer_id:
                await db.execute(
                    "UPDATE users SET balance = balance + ?, referrals_count = referrals_count + 1, total_earned = total_earned + ? WHERE id = ?",
                    (REFERRAL_BONUS, REFERRAL_BONUS, referrer_id)
                )
        else:
            # Race condition: пользователь успели создать в другом запросе — читаем его
            cursor = await db.execute("SELECT id FROM users WHERE tg_id = ?", (tg_id,))
            row = await cursor.fetchone()
            user_id = row["id"] if row else None
            # Обновляем username/first_name если переданы
            if username or first_name:
                await db.execute(
                    "UPDATE users SET username = COALESCE(?, username), first_name = COALESCE(?, first_name) WHERE tg_id = ?",
                    (username, first_name, tg_id)
                )

        # Читаем и возвращаем
        cursor = await db.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        return dict(await cursor.fetchone())


async def get_user_by_tg_id(tg_id: int) -> Optional[dict]:
    """Получить пользователя по Telegram ID."""
    async with get_db_connection() as db:
        cursor = await db.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def get_user_by_id(user_id: int) -> Optional[dict]:
    """Получить пользователя по внутреннему ID."""
    async with get_db_connection() as db:
        cursor = await db.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def get_last_menu_msg_id(user_id: int) -> Optional[int]:
    """Получить ID последнего меню пользователя."""
    async with get_db_connection() as db:
        cursor = await db.execute(
            "SELECT last_menu_msg_id FROM users WHERE id = ?", (user_id,)
        )
        row = await cursor.fetchone()
        return row["last_menu_msg_id"] if row else None


async def set_last_menu_msg_id(user_id: int, msg_id: int) -> bool:
    """Сохранить ID последнего меню пользователя."""
    async with transaction() as db:
        cursor = await db.execute(
            "UPDATE users SET last_menu_msg_id = ? WHERE id = ?", (msg_id, user_id)
        )
        return cursor.rowcount > 0


async def clear_last_menu_msg_id(user_id: int) -> bool:
    """Очистить ID последнего меню пользователя (например, при выдаче ключа)."""
    async with transaction() as db:
        cursor = await db.execute(
            "UPDATE users SET last_menu_msg_id = NULL WHERE id = ?", (user_id,)
        )
        return cursor.rowcount > 0


async def update_balance(user_id: int, amount: float) -> bool:
    """Изменить баланс пользователя (может быть отрицательным)."""
    async with transaction() as db:
        cursor = await db.execute(
            "UPDATE users SET balance = balance + ? WHERE id = ? AND balance + ? >= 0",
            (amount, user_id, amount)
        )
        return cursor.rowcount > 0


async def add_balance_admin(user_id: int, amount: float) -> bool:
    """Админская выдача баланса (без проверки на отрицательный)."""
    async with transaction() as db:
        cursor = await db.execute(
            "UPDATE users SET balance = balance + ? WHERE id = ?",
            (amount, user_id)
        )
        return cursor.rowcount > 0


async def get_all_users_count() -> int:
    """Получить общее количество пользователей."""
    async with get_db_connection() as db:
        cursor = await db.execute("SELECT COUNT(*) as cnt FROM users")
        row = await cursor.fetchone()
        return row["cnt"]


async def get_all_users() -> List[dict]:
    """Получить всех пользователей для рассылки."""
    async with get_db_connection() as db:
        cursor = await db.execute("SELECT tg_id FROM users")
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


# ==================== CATEGORIES ====================

async def get_categories(active_only: bool = True) -> List[dict]:
    """Получить список категорий."""
    async with get_db_connection() as db:
        query = "SELECT * FROM categories"
        if active_only:
            query += " WHERE is_active = 1"
        query += " ORDER BY created_at"
        cursor = await db.execute(query)
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def get_category(category_id: int) -> Optional[dict]:
    """Получить категорию по ID."""
    async with get_db_connection() as db:
        cursor = await db.execute("SELECT * FROM categories WHERE id = ?", (category_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def create_category(name: str, description: str = "") -> int:
    """Создать категорию. Возвращает ID."""
    async with transaction() as db:
        cursor = await db.execute(
            "INSERT INTO categories (name, description) VALUES (?, ?)",
            (name, description)
        )
        return cursor.lastrowid


async def update_category(category_id: int, name: str = None, description: str = None, is_active: bool = None) -> bool:
    """Обновить категорию."""
    async with transaction() as db:
        updates = []
        params = []
        if name is not None:
            updates.append("name = ?")
            params.append(name)
        if description is not None:
            updates.append("description = ?")
            params.append(description)
        if is_active is not None:
            updates.append("is_active = ?")
            params.append(1 if is_active else 0)

        if not updates:
            return False

        params.append(category_id)
        query = f"UPDATE categories SET {', '.join(updates)} WHERE id = ?"
        cursor = await db.execute(query, params)
        return cursor.rowcount > 0


async def delete_category(category_id: int) -> bool:
    """Удалить категорию (каскадно удалит товары и ключи)."""
    async with transaction() as db:
        cursor = await db.execute("DELETE FROM categories WHERE id = ?", (category_id,))
        return cursor.rowcount > 0


# ==================== PRODUCTS ====================

async def get_products(category_id: int, active_only: bool = True) -> List[dict]:
    """Получить список товаров категории с количеством доступных ключей."""
    async with get_db_connection() as db:
        query = """
            SELECT p.*,
                   COUNT(CASE WHEN i.is_sold = 0 THEN 1 END) as available_count
            FROM products p
            LEFT JOIN items i ON i.product_id = p.id
            WHERE p.category_id = ?
        """
        params = [category_id]
        if active_only:
            query += " AND p.is_active = 1"
        query += " GROUP BY p.id ORDER BY p.created_at"
        cursor = await db.execute(query, params)
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def get_product(product_id: int) -> Optional[dict]:
    """Получить товар по ID."""
    async with get_db_connection() as db:
        cursor = await db.execute("SELECT * FROM products WHERE id = ?", (product_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def get_product_with_stock(product_id: int) -> Optional[dict]:
    """Получить товар с количеством доступных ключей."""
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT p.*,
                   COUNT(CASE WHEN i.is_sold = 0 THEN 1 END) as available_count
            FROM products p
            LEFT JOIN items i ON i.product_id = p.id
            WHERE p.id = ?
            GROUP BY p.id
        """, (product_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def create_product(category_id: int, name: str, description: str, price: float, image_file_id: str = None) -> int:
    """Создать товар. Возвращает ID."""
    async with transaction() as db:
        cursor = await db.execute(
            "INSERT INTO products (category_id, name, description, price, image_file_id) VALUES (?, ?, ?, ?, ?)",
            (category_id, name, description, price, image_file_id)
        )
        return cursor.lastrowid


async def update_product(product_id: int, **kwargs) -> bool:
    """Обновить товар."""
    async with transaction() as db:
        allowed = {"name", "description", "price", "image_file_id", "is_active"}
        updates = []
        params = []
        for key, value in kwargs.items():
            if key in allowed:
                updates.append(f"{key} = ?")
                params.append(value)

        if not updates:
            return False

        params.append(product_id)
        query = f"UPDATE products SET {', '.join(updates)} WHERE id = ?"
        cursor = await db.execute(query, params)
        return cursor.rowcount > 0


async def delete_product(product_id: int) -> bool:
    """Удалить товар (каскадно удалит связанные записи)."""
    async with transaction() as db:
        # Сначала удаляем связанные записи из таблиц, где нет ON DELETE CASCADE
        # purchases - внешний ключ БЕЗ каскада
        await db.execute("DELETE FROM purchases WHERE product_id = ?", (product_id,))

        # pending_payments - ссылается на товар, но FK не объявлен (product_id может быть NULL)
        await db.execute("DELETE FROM pending_payments WHERE product_id = ?", (product_id,))

        # items и waitlist имеют ON DELETE CASCADE - удалятся автоматически при удалении продукта
        cursor = await db.execute("DELETE FROM products WHERE id = ?", (product_id,))
        return cursor.rowcount > 0


async def get_products_count() -> int:
    """Общее количество товаров."""
    async with get_db_connection() as db:
        cursor = await db.execute("SELECT COUNT(*) as cnt FROM products")
        row = await cursor.fetchone()
        return row["cnt"]


# ==================== ITEMS (Ключи для автовыдачи) ====================

async def add_items(product_id: int, items_content: List[str]) -> int:
    """Добавить пачку ключей для товара. Возвращает количество добавленных."""
    if not items_content:
        return 0

    async with transaction() as db:
        # Фильтруем пустые строки
        valid_items = [(product_id, content.strip()) for content in items_content if content.strip()]

        if not valid_items:
            return 0

        # Проверяем текущий остаток ДО добавления
        cursor = await db.execute(
            "SELECT COUNT(*) as cnt FROM items WHERE product_id = ? AND is_sold = 0",
            (product_id,)
        )
        row = await cursor.fetchone()
        old_available = row["cnt"] if row else 0

        await db.executemany(
            "INSERT INTO items (product_id, content) VALUES (?, ?)",
            valid_items
        )

        added = len(valid_items)
        new_available = old_available + added

        # Если товар был недоступен (0 ключей), а стал доступен (>0) — ставим уведомление в outbox
        if old_available == 0 and new_available > 0:
            # Получаем пользователей из листа ожидания
            waitlist_users = await get_waitlist_users(product_id)
            if waitlist_users:
                product = await get_product(product_id)
                if product:
                    user_tg_ids = [u["tg_id"] for u in waitlist_users]
                    await enqueue_notification("waitlist", {
                        "product_id": product_id,
                        "product_name": product["name"],
                        "user_ids": user_tg_ids
                    }, db)
                    # Очищаем лист ожидания — уведомление в outbox гарантирует доставку
                    await clear_waitlist_for_product(product_id, db)

        # Если остаток стал >= 3, сбрасываем флаг low_stock_alerted
        if new_available >= 3:
            await db.execute(
                "UPDATE products SET low_stock_alerted = 0 WHERE id = ? AND low_stock_alerted = 1",
                (product_id,)
            )

        return added


async def get_available_item(product_id: int) -> Optional[dict]:
    """Получить один доступный ключ для товара (для покупки)."""
    async with get_db_connection() as db:
        cursor = await db.execute(
            "SELECT * FROM items WHERE product_id = ? AND is_sold = 0 ORDER BY created_at LIMIT 1",
            (product_id,)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


async def mark_item_sold(item_id: int, user_id: int) -> bool:
    """Отметить ключ как проданный."""
    async with transaction() as db:
        cursor = await db.execute(
            "UPDATE items SET is_sold = 1, sold_to = ?, sold_at = CURRENT_TIMESTAMP WHERE id = ? AND is_sold = 0",
            (user_id, item_id)
        )
        return cursor.rowcount > 0


async def get_items_count(product_id: int, sold: bool = None) -> int:
    """Получить количество ключей товара."""
    async with get_db_connection() as db:
        query = "SELECT COUNT(*) as cnt FROM items WHERE product_id = ?"
        params = [product_id]
        if sold is not None:
            query += " AND is_sold = ?"
            params.append(1 if sold else 0)
        cursor = await db.execute(query, params)
        row = await cursor.fetchone()
        return row["cnt"]


async def get_sold_items(product_id: int) -> List[dict]:
    """Получить проданные ключи товара."""
    async with get_db_connection() as db:
        cursor = await db.execute(
            "SELECT i.*, u.tg_id, u.username FROM items i JOIN users u ON u.id = i.sold_to WHERE i.product_id = ? AND i.is_sold = 1 ORDER BY i.sold_at DESC",
            (product_id,)
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


# ==================== PURCHASES ====================

async def create_purchase(user_id: int, product_id: int, item_id: int, amount: float) -> int:
    """Создать запись о покупке. Возвращает ID покупки."""
    async with transaction() as db:
        cursor = await db.execute(
            "INSERT INTO purchases (user_id, product_id, item_id, amount) VALUES (?, ?, ?, ?)",
            (user_id, product_id, item_id, amount)
        )
        return cursor.lastrowid


async def get_user_purchases(user_id: int, limit: int = 50) -> List[dict]:
    """Получить историю покупок пользователя."""
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT p.*, pr.name as product_name, i.content as item_content
            FROM purchases p
            JOIN products pr ON pr.id = p.product_id
            LEFT JOIN items i ON i.id = p.item_id
            WHERE p.user_id = ?
            ORDER BY p.created_at DESC
            LIMIT ?
        """, (user_id, limit))
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def get_purchase(purchase_id: int) -> Optional[dict]:
    """Получить покупку по ID с деталями товара и ключом."""
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT p.*, pr.name as product_name, i.content as item_content
            FROM purchases p
            JOIN products pr ON pr.id = p.product_id
            LEFT JOIN items i ON i.id = p.item_id
            WHERE p.id = ?
        """, (purchase_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def get_stats() -> dict:
    """Получить статистику для админки."""
    async with get_db_connection() as db:
        # Пользователи
        cursor = await db.execute("SELECT COUNT(*) as cnt FROM users")
        users_count = (await cursor.fetchone())["cnt"]

        # Товары
        cursor = await db.execute("SELECT COUNT(*) as cnt FROM products WHERE is_active = 1")
        products_count = (await cursor.fetchone())["cnt"]

        # Категории
        cursor = await db.execute("SELECT COUNT(*) as cnt FROM categories WHERE is_active = 1")
        categories_count = (await cursor.fetchone())["cnt"]

        # Продажи и выручка
        cursor = await db.execute("SELECT COUNT(*) as cnt, COALESCE(SUM(amount), 0) as total FROM purchases")
        row = await cursor.fetchone()
        sales_count = row["cnt"]
        total_revenue = row["total"]

        # Доступные ключи
        cursor = await db.execute("SELECT COUNT(*) as cnt FROM items WHERE is_sold = 0")
        available_keys = (await cursor.fetchone())["cnt"]

        # Проданные ключи
        cursor = await db.execute("SELECT COUNT(*) as cnt FROM items WHERE is_sold = 1")
        sold_keys = (await cursor.fetchone())["cnt"]

        return {
            "users_count": users_count,
            "products_count": products_count,
            "categories_count": categories_count,
            "sales_count": sales_count,
            "total_revenue": total_revenue,
            "available_keys": available_keys,
            "sold_keys": sold_keys,
        }


# ==================== REFERRAL ====================

async def process_referral_earning(referrer_id: int, amount: float) -> bool:
    """Начислить реферальный бонус от покупки реферала."""
    if REFERRAL_PERCENT <= 0:
        return False

    bonus = round(amount * REFERRAL_PERCENT / 100, 2)
    if bonus <= 0:
        return False

    async with transaction() as db:
        cursor = await db.execute(
            "UPDATE users SET balance = balance + ?, total_earned = total_earned + ? WHERE id = ?",
            (bonus, bonus, referrer_id)
        )
        return cursor.rowcount > 0


async def get_user_referrals(user_id: int) -> List[dict]:
    """Получить список рефералов пользователя."""
    async with get_db_connection() as db:
        cursor = await db.execute(
            "SELECT tg_id, username, first_name, created_at, balance FROM users WHERE referrer_id = ? ORDER BY created_at DESC",
            (user_id,)
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


# ==================== ATOMIC PURCHASE ====================

class PurchaseError(Exception):
    """Ошибка при покупке."""
    pass


async def process_purchase(user_id: int, product_id: int) -> Tuple[dict, dict]:
    """
    Атомарная покупка: списание баланса + выдача ключа + запись покупки.
    Возвращает (product, item).
    Выбрасывает PurchaseError с описанием ошибки.
    Защита от двойной продажи: BEGIN IMMEDIATE + проверка rowcount при UPDATE items.
    """
    async with transaction() as db:
        # Получаем пользователя
        cursor = await db.execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        )
        user = await cursor.fetchone()
        if not user:
            raise PurchaseError("Пользователь не найден")
        user = dict(user)

        # Получаем товар
        cursor = await db.execute(
            "SELECT * FROM products WHERE id = ? AND is_active = 1", (product_id,)
        )
        product = await cursor.fetchone()
        if not product:
            raise PurchaseError("Товар не найден или неактивен")
        product = dict(product)

        # Проверка баланса
        if user["balance"] < product["price"]:
            raise PurchaseError(f"Недостаточно средств. Нужно: {product['price']}, есть: {user['balance']}")

        # Поиск доступного ключа
        cursor = await db.execute(
            "SELECT * FROM items WHERE product_id = ? AND is_sold = 0 ORDER BY created_at LIMIT 1",
            (product_id,)
        )
        item = await cursor.fetchone()
        if not item:
            raise PurchaseError("Товар закончился (нет доступных ключей)")
        item = dict(item)

        # Списываем баланс
        await db.execute(
            "UPDATE users SET balance = balance - ? WHERE id = ?",
            (product["price"], user_id)
        )

        # Отмечаем ключ как проданный с защитой от повторной продажи
        # WHERE is_sold = 0 гарантирует, что ключ продается только один раз
        cursor = await db.execute(
            "UPDATE items SET is_sold = 1, sold_to = ?, sold_at = CURRENT_TIMESTAMP WHERE id = ? AND is_sold = 0",
            (user_id, item["id"])
        )
        if cursor.rowcount == 0:
            # Ключ успели купить в другой транзакции
            raise PurchaseError("Товар только что купили, попробуйте снова")

        # Создаем запись о покупке
        await db.execute(
            "INSERT INTO purchases (user_id, product_id, item_id, amount) VALUES (?, ?, ?, ?)",
            (user_id, product_id, item["id"], product["price"])
        )

        # Реферальный бонус
        if user["referrer_id"]:
            bonus = round(product["price"] * REFERRAL_PERCENT / 100, 2)
            if bonus > 0:
                await db.execute(
                    "UPDATE users SET balance = balance + ?, total_earned = total_earned + ? WHERE id = ?",
                    (bonus, bonus, user["referrer_id"])
                )

        # Проверяем остаток ключей ПОСЛЕ покупки (в той же транзакции)
        cursor = await db.execute(
            "SELECT COUNT(*) as cnt FROM items WHERE product_id = ? AND is_sold = 0",
            (product_id,)
        )
        row = await cursor.fetchone()
        remaining = row["cnt"] if row else 0

        # Если остаток < 3 и флаг low_stock_alerted не установлен — ставим алерт в outbox
        if remaining < 3:
            cursor = await db.execute(
                "SELECT low_stock_alerted FROM products WHERE id = ?",
                (product_id,)
            )
            prod_row = await cursor.fetchone()
            if prod_row and prod_row["low_stock_alerted"] == 0:
                # Устанавливаем флаг, чтобы не спамить
                await db.execute(
                    "UPDATE products SET low_stock_alerted = 1 WHERE id = ?",
                    (product_id,)
                )
                # Ставим уведомление в outbox (в той же транзакции — атомарно)
                await enqueue_notification("low_stock", {
                    "message": f"⚠️ Внимание! Заканчивается товар: <b>{product['name']}</b>. Осталось ключей: <b>{remaining}</b> шт."
                }, db)

        # Возвращаем обновленные данные
        product["available_count"] = remaining
        return product, item


# ==================== WAITLIST ====================

async def add_to_waitlist(user_id: int, product_id: int) -> bool:
    """
    Добавить пользователя в лист ожидания товара.
    Возвращает True, если добавлен (был не в списке), False если уже был.
    """
    async with transaction() as db:
        try:
            await db.execute(
                "INSERT INTO waitlist (user_id, product_id) VALUES (?, ?)",
                (user_id, product_id)
            )
            return True
        except aiosqlite.IntegrityError:
            # Уже есть в списке (UNIQUE constraint)
            return False


async def get_waitlist_users(product_id: int) -> List[dict]:
    """Получить список пользователей в листе ожидания для товара."""
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT w.*, u.tg_id, u.username, u.first_name
            FROM waitlist w
            JOIN users u ON u.id = w.user_id
            WHERE w.product_id = ?
        """, (product_id,))
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def clear_waitlist_for_product(product_id: int, db: aiosqlite.Connection = None) -> int:
    """
    Удалить всех пользователей из листа ожидания для товара. Возвращает количество удалённых.
    Если передан db — использует его (для вызова внутри транзакции, атомарно).
    Иначе создаёт своё соединение (для вызова вне транзакции).
    """
    if db is not None:
        cursor = await db.execute("DELETE FROM waitlist WHERE product_id = ?", (product_id,))
        return cursor.rowcount
    else:
        async with transaction() as db:
            cursor = await db.execute("DELETE FROM waitlist WHERE product_id = ?", (product_id,))
            return cursor.rowcount


# ==================== PENDING PAYMENTS ====================

async def create_pending_payment(user_id: int, product_id: Optional[int], payment_method: str, invoice_payload: str = None) -> int:
    """Создать запись об ожидаемом платеже. Возвращает ID записи."""
    async with transaction() as db:
        cursor = await db.execute(
            "INSERT INTO pending_payments (user_id, product_id, payment_method, invoice_payload) VALUES (?, ?, ?, ?)",
            (user_id, product_id, payment_method, invoice_payload)
        )
        return cursor.lastrowid


async def get_pending_payments_for_reminder(minutes: int = 15) -> List[dict]:
    """Получить ожидаемые платежи старше указанного количества минут, для которых не отправлено напоминание."""
    async with get_db_connection() as db:
        cursor = await db.execute("""
            SELECT pp.*, p.name as product_name, u.tg_id
            FROM pending_payments pp
            LEFT JOIN products p ON p.id = pp.product_id
            JOIN users u ON u.id = pp.user_id
            WHERE pp.reminder_sent = 0
              AND pp.created_at <= datetime('now', ? || ' minutes')
        """, (f"-{minutes}",))
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def mark_pending_payment_reminded(pending_id: int) -> bool:
    """Отметить, что напоминание для платежа отправлено."""
    async with transaction() as db:
        cursor = await db.execute(
            "UPDATE pending_payments SET reminder_sent = 1 WHERE id = ?",
            (pending_id,)
        )
        return cursor.rowcount > 0


async def delete_pending_payment(user_id: int, product_id: Optional[int], invoice_payload: str = None) -> bool:
    """Удалить запись об ожидаемом платеже (после успешной оплаты)."""
    async with transaction() as db:
        if product_id is None:
            # Для NULL product_id используем IS NULL
            if invoice_payload:
                cursor = await db.execute(
                    "DELETE FROM pending_payments WHERE user_id = ? AND product_id IS NULL AND invoice_payload = ?",
                    (user_id, invoice_payload)
                )
            else:
                cursor = await db.execute(
                    "DELETE FROM pending_payments WHERE user_id = ? AND product_id IS NULL",
                    (user_id,)
                )
        else:
            if invoice_payload:
                cursor = await db.execute(
                    "DELETE FROM pending_payments WHERE user_id = ? AND product_id = ? AND invoice_payload = ?",
                    (user_id, product_id, invoice_payload)
                )
            else:
                cursor = await db.execute(
                    "DELETE FROM pending_payments WHERE user_id = ? AND product_id = ?",
                    (user_id, product_id)
                )
        return cursor.rowcount > 0


# ==================== NOTIFICATION OUTBOX ====================

async def enqueue_notification(notification_type: str, payload: dict, db: aiosqlite.Connection = None) -> int:
    """
    Добавить уведомление в outbox очередь.
    Если передан db — использует его (для вызова внутри транзакции, атомарно).
    Иначе создаёт своё соединение (для вызова вне транзакции).
    Возвращает ID записи.
    """
    if db is not None:
        cursor = await db.execute(
            "INSERT INTO notification_outbox (type, payload) VALUES (?, ?)",
            (notification_type, json.dumps(payload, ensure_ascii=False))
        )
        return cursor.lastrowid
    else:
        async with get_db_connection() as db:
            cursor = await db.execute(
                "INSERT INTO notification_outbox (type, payload) VALUES (?, ?)",
                (notification_type, json.dumps(payload, ensure_ascii=False))
            )
            return cursor.lastrowid


async def fetch_pending_notifications(batch_size: int = 50) -> List[dict]:
    """
    Получить pending уведомления из outbox БЕЗ изменения статуса.
    Возвращает список уведомлений для обработки.
    """
    async with get_db_connection() as db:
        cursor = await db.execute(
            "SELECT id, type, payload FROM notification_outbox WHERE status = 'pending' ORDER BY created_at LIMIT ?",
            (batch_size,)
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def mark_notification_sent(notif_id: int) -> bool:
    """Отметить уведомление как отправленное."""
    async with transaction() as db:
        cursor = await db.execute(
            "UPDATE notification_outbox SET status = 'sent', sent_at = CURRENT_TIMESTAMP WHERE id = ?",
            (notif_id,)
        )
        return cursor.rowcount > 0


async def mark_notification_failed(notif_id: int) -> bool:
    """Отметить уведомление как неудачное (увеличить счетчик попыток)."""
    async with transaction() as db:
        cursor = await db.execute(
            "UPDATE notification_outbox SET status = 'failed', attempts = attempts + 1 WHERE id = ?",
            (notif_id,)
        )
        return cursor.rowcount > 0


async def mark_notifications_sent(notif_ids: list[int]) -> int:
    """Пакетно отметить уведомления как отправленные. Возвращает количество обновлённых."""
    if not notif_ids:
        return 0
    async with transaction() as db:
        placeholders = ",".join("?" * len(notif_ids))
        cursor = await db.execute(
            f"UPDATE notification_outbox SET status = 'sent', sent_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})",
            notif_ids
        )
        return cursor.rowcount


async def mark_notifications_failed(notif_ids: list[int]) -> int:
    """Пакетно отметить уведомления как неудачные. Возвращает количество обновлённых."""
    if not notif_ids:
        return 0
    async with transaction() as db:
        placeholders = ",".join("?" * len(notif_ids))
        cursor = await db.execute(
            f"UPDATE notification_outbox SET status = 'failed', attempts = attempts + 1 WHERE id IN ({placeholders})",
            notif_ids
        )
        return cursor.rowcount


async def process_notification_outbox(batch_size: int = 50) -> dict:
    """
    Обработать pending уведомления из outbox.
    ВАЖНО: Сначала читаем все уведомления, ЗАКРЫВАЕМ транзакцию,
    потом отправляем в Telegram, потом пакетно обновляем статусы в 1-2 транзакциях.
    Возвращает статистику: sent, failed, skipped.
    """
    if not _bot_instance:
        return {"sent": 0, "failed": 0, "skipped": 0, "reason": "bot_not_set"}

    # 1. Читаем уведомления (короткая транзакция только на чтение)
    notifications = await fetch_pending_notifications(batch_size)

    sent_ids = []
    failed_ids = []

    # 2. Отправляем уведомления ВНЕ транзакции БД
    for notif in notifications:
        notif_id = notif["id"]
        notif_type = notif["type"]
        try:
            payload = json.loads(notif["payload"])

            if notif_type == "waitlist":
                await _send_waitlist_notification(payload)
            elif notif_type == "low_stock":
                await _send_admin_alert(payload["message"])
            elif notif_type == "payment_reminder":
                await _send_payment_reminder(payload)
            else:
                logger.warning(f"Unknown notification type: {notif_type}")
                failed_ids.append(notif_id)
                continue

            sent_ids.append(notif_id)
        except Exception as e:
            logger.error(f"Failed to send notification {notif_id}: {e}")
            failed_ids.append(notif_id)

    # 3. Пакетно обновляем статусы — 1-2 транзакции вместо N
    sent_count = 0
    failed_count = 0
    if sent_ids:
        sent_count = await mark_notifications_sent(sent_ids)
    if failed_ids:
        failed_count = await mark_notifications_failed(failed_ids)

    return {"sent": sent_count, "failed": failed_count, "skipped": 0}


async def _send_waitlist_notification(payload: dict):
    """Отправить уведомление пользователям из листа ожидания."""
    # Ленивый импорт чтобы избежать циклических импортов
    from utils.ui import send_clean_menu
    from database.db import get_user_by_tg_id

    product_id = payload["product_id"]
    product_name = payload["product_name"]
    user_ids = payload["user_ids"]  # список tg_id

    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🛒 Купить", callback_data=f"buy_{product_id}"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu"))

    for tg_id in user_ids:
        try:
            user = await get_user_by_tg_id(tg_id)
            if not user:
                continue
            await send_clean_menu(
                _bot_instance,
                tg_id,
                user["id"],
                f"🔥 Товар <b>{product_name}</b> снова в наличии! Успейте купить",
                reply_markup=builder.as_markup(),
                parse_mode="HTML"
            )
        except Exception as e:
            # Если пользователь заблокировал бота — просто логируем и продолжаем
            logger.warning(f"Failed to notify waitlist user {tg_id}: {e}")


async def _send_payment_reminder(payload: dict):
    """Отправить напоминание о брошенной оплате."""
    # Ленивый импорт чтобы избежать циклических импортов
    from utils.ui import send_clean_menu
    from database.db import get_user_by_tg_id

    user_tg_id = payload["user_tg_id"]
    product_name = payload["product_name"]
    product_id = payload.get("product_id")

    builder = InlineKeyboardBuilder()
    if product_id is not None:
        builder.row(InlineKeyboardButton(text="💳 Продолжить оплату", callback_data=f"buy_{product_id}"))
    else:
        builder.row(InlineKeyboardButton(text="💳 Пополнить баланс", callback_data="topup"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu"))

    try:
        user = await get_user_by_tg_id(user_tg_id)
        if user:
            await send_clean_menu(
                _bot_instance,
                user_tg_id,
                user["id"],
                f"⏳ Вы не завершили покупку товара <b>{product_name}</b>. Ключ всё ещё ждёт вас!",
                reply_markup=builder.as_markup(),
                parse_mode="HTML"
            )
    except Exception as e:
        logger.warning(f"Failed to send payment reminder to {user_tg_id}: {e}")


async def close_db():
    """
    Функция для совместимости с main.py.
    При новой архитектуре соединения создаются и закрываются в каждом контексте,
    поэтому здесь ничего не нужно делать.
    """
    pass