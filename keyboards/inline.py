from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder
from typing import List, Optional
from config import CURRENCY, ITEMS_PER_PAGE


def main_menu_kb(is_admin: bool = False) -> InlineKeyboardMarkup:
    """Главное меню пользователя."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🛍 Каталог", callback_data="catalog"))
    builder.row(
        InlineKeyboardButton(text="👤 Профиль", callback_data="profile"),
        InlineKeyboardButton(text="📦 История заказов", callback_data="history")
    )
    builder.row(
        InlineKeyboardButton(text="💳 Пополнить баланс", callback_data="topup"),
        InlineKeyboardButton(text="👥 Реферальная система", callback_data="referral")
    )
    if is_admin:
        builder.row(InlineKeyboardButton(text="⚙️ Админ-панель", callback_data="admin_panel"))
    return builder.as_markup()


def categories_kb(categories: List[dict], page: int = 0) -> InlineKeyboardMarkup:
    """Клавиатура списка категорий с пагинацией."""
    builder = InlineKeyboardBuilder()

    start = page * ITEMS_PER_PAGE
    end = start + ITEMS_PER_PAGE
    page_categories = categories[start:end]

    for cat in page_categories:
        builder.row(InlineKeyboardButton(
            text=f"📁 {cat['name']}",
            callback_data=f"cat_{cat['id']}"
        ))

    # Навигация пагинации
    nav_buttons = []
    if page > 0:
        nav_buttons.append(InlineKeyboardButton(text="◀️ Назад", callback_data=f"cat_page_{page - 1}"))
    if end < len(categories):
        nav_buttons.append(InlineKeyboardButton(text="Вперед ▶️", callback_data=f"cat_page_{page + 1}"))
    if nav_buttons:
        builder.row(*nav_buttons)

    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu"))
    return builder.as_markup()


def products_kb(products: List[dict], category_id: int, page: int = 0) -> InlineKeyboardMarkup:
    """Клавиатура списка товаров с пагинацией."""
    builder = InlineKeyboardBuilder()

    start = page * ITEMS_PER_PAGE
    end = start + ITEMS_PER_PAGE
    page_products = products[start:end]

    for prod in page_products:
        builder.row(InlineKeyboardButton(
            text=f"📦 {prod['name']} — {prod['price']}{CURRENCY}",
            callback_data=f"prod_{prod['id']}"
        ))

    # Навигация пагинации
    nav_buttons = []
    if page > 0:
        nav_buttons.append(InlineKeyboardButton(text="◀️ Назад", callback_data=f"prod_page_{category_id}_{page - 1}"))
    if end < len(products):
        nav_buttons.append(InlineKeyboardButton(text="Вперед ▶️", callback_data=f"prod_page_{category_id}_{page + 1}"))
    if nav_buttons:
        builder.row(*nav_buttons)

    builder.row(InlineKeyboardButton(text="🔙 К категориям", callback_data="catalog"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu"))
    return builder.as_markup()


def product_kb(product_id: int, available_count: int = 0, category_id: int = 0) -> InlineKeyboardMarkup:
    """Клавиатура карточки товара."""
    builder = InlineKeyboardBuilder()

    if available_count > 0:
        builder.row(InlineKeyboardButton(text="💳 Купить", callback_data=f"buy_{product_id}"))
    else:
        builder.row(InlineKeyboardButton(text="🔔 Уведомить о появлении", callback_data=f"notify_{product_id}"))

    builder.row(
        InlineKeyboardButton(text="🔙 К товарам", callback_data=f"cat_{category_id}"),
        InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")
    )
    return builder.as_markup()


def profile_kb() -> InlineKeyboardMarkup:
    """Клавиатура профиля."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="💳 Пополнить баланс", callback_data="topup"))
    builder.row(InlineKeyboardButton(text="👥 Реферальная система", callback_data="referral"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu"))
    return builder.as_markup()


def history_kb(purchases: List[dict], page: int = 0) -> InlineKeyboardMarkup:
    """Клавиатура истории заказов с пагинацией."""
    builder = InlineKeyboardBuilder()

    start = page * ITEMS_PER_PAGE
    end = start + ITEMS_PER_PAGE
    page_purchases = purchases[start:end]

    for pur in page_purchases:
        # Краткое описание для кнопки
        text = f"📦 {pur['product_name']} — {pur['amount']}{CURRENCY}"
        if pur.get('item_content'):
            text += " ✅"
        builder.row(InlineKeyboardButton(text=text, callback_data=f"pur_{pur['id']}"))

    # Навигация пагинации
    nav_buttons = []
    if page > 0:
        nav_buttons.append(InlineKeyboardButton(text="◀️ Назад", callback_data=f"hist_page_{page - 1}"))
    if end < len(purchases):
        nav_buttons.append(InlineKeyboardButton(text="Вперед ▶️", callback_data=f"hist_page_{page + 1}"))
    if nav_buttons:
        builder.row(*nav_buttons)

    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu"))
    return builder.as_markup()


def purchase_detail_kb(purchase_id: int) -> InlineKeyboardMarkup:
    """Клавиатура деталей покупки."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 К истории", callback_data="history"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu"))
    return builder.as_markup()


def purchase_success_kb(category_id: int) -> InlineKeyboardMarkup:
    """Клавиатура успешной покупки (без кнопки листа ожидания)."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⬅️ К товарам", callback_data=f"cat_{category_id}"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu"))
    return builder.as_markup()


def referral_kb(bot_username: str, user_id: int) -> InlineKeyboardMarkup:
    """Клавиатура реферальной системы."""
    builder = InlineKeyboardBuilder()
    ref_link = f"https://t.me/{bot_username}?start={user_id}"
    builder.row(InlineKeyboardButton(text="🔗 Моя реферальная ссылка", url=ref_link))
    builder.row(InlineKeyboardButton(text="📋 Скопировать ссылку", callback_data=f"copy_ref_{user_id}"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu"))
    return builder.as_markup()


def payment_kb() -> InlineKeyboardMarkup:
    """Клавиатура пополнения баланса."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⭐ Telegram Stars", callback_data="pay_stars"))
    builder.row(InlineKeyboardButton(text="🔙 Назад", callback_data="profile"))
    return builder.as_markup()


def stars_amounts_kb() -> InlineKeyboardMarkup:
    """Клавиатура выбора суммы Stars."""
    builder = InlineKeyboardBuilder()
    amounts = [50, 100, 250, 500, 1000]
    for i in range(0, len(amounts), 2):
        row = []
        row.append(InlineKeyboardButton(text=f"⭐ {amounts[i]}", callback_data=f"stars_{amounts[i]}"))
        if i + 1 < len(amounts):
            row.append(InlineKeyboardButton(text=f"⭐ {amounts[i + 1]}", callback_data=f"stars_{amounts[i + 1]}"))
        builder.row(*row)
    builder.row(InlineKeyboardButton(text="🔙 Назад", callback_data="topup"))
    return builder.as_markup()


# ==================== ADMIN KEYBOARDS ====================

def admin_kb() -> InlineKeyboardMarkup:
    """Главное меню админ-панели."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats"))
    builder.row(
        InlineKeyboardButton(text="➕ Категория", callback_data="admin_add_cat"),
        InlineKeyboardButton(text="➖ Категория", callback_data="admin_del_cat")
    )
    builder.row(
        InlineKeyboardButton(text="➕ Товар", callback_data="admin_add_prod"),
        InlineKeyboardButton(text="➖ Товар", callback_data="admin_del_prod")
    )
    builder.row(InlineKeyboardButton(text="📥 Загрузить ключи", callback_data="admin_load_keys"))
    builder.row(InlineKeyboardButton(text="📢 Рассылка", callback_data="admin_broadcast"))
    builder.row(InlineKeyboardButton(text="💰 Выдать баланс", callback_data="admin_give_balance"))
    builder.row(InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu"))
    return builder.as_markup()


def admin_categories_kb(categories: List[dict], action: str = "view") -> InlineKeyboardMarkup:
    """Клавиатура управления категориями."""
    builder = InlineKeyboardBuilder()

    for cat in categories:
        status = "✅" if cat["is_active"] else "❌"
        if action == "delete":
            text = f"🗑 {status} {cat['name']}"
            cb = f"admin_delcat_{cat['id']}"
        else:
            text = f"{status} {cat['name']}"
            cb = f"noop"
        builder.row(InlineKeyboardButton(text=text, callback_data=cb))

    builder.row(InlineKeyboardButton(text="🔙 Админ-панель", callback_data="admin_panel"))
    return builder.as_markup()


def admin_products_kb(products: List[dict], category_id: int, action: str = "view") -> InlineKeyboardMarkup:
    """Клавиатура управления товарами."""
    builder = InlineKeyboardBuilder()

    for prod in products:
        status = "✅" if prod["is_active"] else "❌"
        stock = prod.get("available_count", 0)
        if action == "delete":
            text = f"🗑 {status} {prod['name']} ({stock} шт.)"
            cb = f"admin_delprod_{prod['id']}"
        elif action == "load_keys":
            text = f"📥 {status} {prod['name']} ({stock} шт.)"
            cb = f"admin_loadkeys_{prod['id']}"
        else:
            text = f"{status} {prod['name']} — {prod['price']}{CURRENCY} ({stock} шт.)"
            cb = "noop"
        builder.row(InlineKeyboardButton(text=text, callback_data=cb))

    builder.row(InlineKeyboardButton(text="🔙 Админ-панель", callback_data="admin_panel"))
    return builder.as_markup()


def admin_category_select_kb(categories: List[dict], action: str) -> InlineKeyboardMarkup:
    """Выбор категории для создания товара / загрузки ключей."""
    builder = InlineKeyboardBuilder()

    for cat in categories:
        if not cat["is_active"]:
            continue
        builder.row(InlineKeyboardButton(
            text=f"📁 {cat['name']}",
            callback_data=f"admin_cat_{action}_{cat['id']}"
        ))

    builder.row(InlineKeyboardButton(text="🔙 Админ-панель", callback_data="admin_panel"))
    return builder.as_markup()


def confirm_kb(action: str, item_id: int) -> InlineKeyboardMarkup:
    """Клавиатура подтверждения удаления."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Да, удалить", callback_data=f"confirm_{action}_{item_id}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="admin_panel")
    )
    return builder.as_markup()


def broadcast_confirm_kb() -> InlineKeyboardMarkup:
    """Подтверждение рассылки."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Отправить", callback_data="broadcast_send"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="admin_panel")
    )
    return builder.as_markup()


def broadcast_type_kb() -> InlineKeyboardMarkup:
    """Выбор типа рассылки."""
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📝 Текст", callback_data="broadcast_text"),
        InlineKeyboardButton(text="🖼 Фото + текст", callback_data="broadcast_photo")
    )
    builder.row(InlineKeyboardButton(text="🔙 Админ-панель", callback_data="admin_panel"))
    return builder.as_markup()


def back_to_admin_kb() -> InlineKeyboardMarkup:
    """Кнопка назад в админку."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 Админ-панель", callback_data="admin_panel"))
    return builder.as_markup()