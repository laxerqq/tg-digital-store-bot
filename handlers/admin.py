import logging
from aiogram import Router, F, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.exceptions import TelegramForbiddenError

from config import ADMIN_IDS, CURRENCY
from database.db import (
    get_user_by_tg_id, get_categories, get_category, get_products,
    get_product_with_stock, create_category, update_category, delete_category,
    create_product, update_product, delete_product, add_items, get_stats,
    get_all_users, add_balance_admin, get_user_by_id, get_all_users_count,
    get_waitlist_users, clear_waitlist_for_product
)
from keyboards.inline import (
    admin_kb, admin_categories_kb, admin_products_kb,
    admin_category_select_kb, confirm_kb, broadcast_confirm_kb,
    broadcast_type_kb, back_to_admin_kb
)
from handlers.utils import safe_edit_or_answer, safe_answer_callback
from utils.ui import send_clean_menu, send_key_message, update_menu_in_place

logger = logging.getLogger(__name__)
router = Router()


# ==================== FSM STATES ====================

class AdminStates(StatesGroup):
    # Категории
    add_cat_name = State()
    add_cat_desc = State()

    # Товары
    add_prod_cat = State()
    add_prod_name = State()
    add_prod_desc = State()
    add_prod_price = State()
    add_prod_photo = State()

    # Загрузка ключей
    load_keys_prod = State()
    load_keys_content = State()

    # Рассылка
    broadcast_type = State()
    broadcast_text = State()
    broadcast_photo = State()
    broadcast_caption = State()

    # Выдача баланса
    give_balance_user = State()
    give_balance_amount = State()


# ==================== ADMIN CHECK ====================

def is_admin(tg_id: int) -> bool:
    return tg_id in ADMIN_IDS


async def admin_only(callback: types.CallbackQuery) -> bool:
    """Проверка админских прав."""
    if not is_admin(callback.from_user.id):
        await safe_answer_callback(callback, "❌ Нет доступа", show_alert=True)
        return False
    return True


async def admin_only_msg(message: types.Message) -> bool:
    """Проверка админских прав для сообщений."""
    if not is_admin(message.from_user.id):
        await message.answer("❌ Нет доступа")
        return False
    return True


async def get_admin_user(message_or_callback) -> dict:
    """Получить пользователя-админа из БД."""
    tg_id = message_or_callback.from_user.id
    user = await get_user_by_tg_id(tg_id)
    return user


async def edit_admin_menu(callback: types.CallbackQuery, user: dict, text: str, reply_markup=None, parse_mode: str = "HTML"):
    """Редактировать админ-меню на месте, обновляя last_menu_msg_id."""
    msg = await safe_edit_or_answer(callback, text, reply_markup=reply_markup, parse_mode=parse_mode)
    await update_menu_in_place(
        callback.bot,
        callback.message.chat.id,
        user["id"],
        msg.message_id,
        text,
        reply_markup=reply_markup,
        parse_mode=parse_mode
    )
    return msg


async def send_admin_menu(message: types.Message, user: dict, text: str, reply_markup=None, parse_mode: str = "HTML"):
    """Отправить админ-меню через clean chat (удаляет старое)."""
    return await send_clean_menu(
        message.bot,
        message.chat.id,
        user["id"],
        text,
        reply_markup=reply_markup,
        parse_mode=parse_mode
    )


# ==================== ADMIN PANEL ====================

@router.message(Command("admin"))
async def cmd_admin(message: types.Message, state: FSMContext):
    """Команда /admin - открыть админ-панель."""
    await state.clear()
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    stats = await get_stats()
    text = (
        f"⚙️ <b>Админ-панель</b>\n\n"
        f"📊 <b>Статистика:</b>\n"
        f"👥 Пользователей: <b>{stats['users_count']}</b>\n"
        f"📁 Категорий: <b>{stats['categories_count']}</b>\n"
        f"📦 Товаров: <b>{stats['products_count']}</b>\n"
        f"🔑 Ключей в наличии: <b>{stats['available_keys']}</b>\n"
        f"✅ Продано ключей: <b>{stats['sold_keys']}</b>\n"
        f"💰 Продаж: <b>{stats['sales_count']}</b>\n"
        f"💵 Выручка: <b>{stats['total_revenue']:.2f} {CURRENCY}</b>"
    )
    await send_admin_menu(message, user, text, reply_markup=admin_kb(), parse_mode="HTML")


@router.callback_query(F.data == "admin_panel")
async def cb_admin_panel(callback: types.CallbackQuery, state: FSMContext):
    """Открыть админ-панель из колбэка (сбрасывает FSM)."""
    await state.clear()
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    stats = await get_stats()
    text = (
        f"⚙️ <b>Админ-панель</b>\n\n"
        f"📊 <b>Статистика:</b>\n"
        f"👥 Пользователей: <b>{stats['users_count']}</b>\n"
        f"📁 Категорий: <b>{stats['categories_count']}</b>\n"
        f"📦 Товаров: <b>{stats['products_count']}</b>\n"
        f"🔑 Ключей в наличии: <b>{stats['available_keys']}</b>\n"
        f"✅ Продано ключей: <b>{stats['sold_keys']}</b>\n"
        f"💰 Продаж: <b>{stats['sales_count']}</b>\n"
        f"💵 Выручка: <b>{stats['total_revenue']:.2f} {CURRENCY}</b>"
    )
    await edit_admin_menu(callback, user, text, reply_markup=admin_kb(), parse_mode="HTML")
    await safe_answer_callback(callback)


@router.callback_query(F.data == "admin_stats")
async def cb_admin_stats(callback: types.CallbackQuery):
    """Показать подробную статистику."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    stats = await get_stats()
    text = (
        f"📊 <b>Подробная статистика</b>\n\n"
        f"👥 Пользователей: <b>{stats['users_count']}</b>\n"
        f"📁 Категорий (активных): <b>{stats['categories_count']}</b>\n"
        f"📦 Товаров (активных): <b>{stats['products_count']}</b>\n"
        f"🔑 Ключей в наличии: <b>{stats['available_keys']}</b>\n"
        f"✅ Продано ключей: <b>{stats['sold_keys']}</b>\n"
        f"💰 Всего продаж: <b>{stats['sales_count']}</b>\n"
        f"💵 Общая выручка: <b>{stats['total_revenue']:.2f} {CURRENCY}</b>"
    )
    await edit_admin_menu(callback, user, text, reply_markup=back_to_admin_kb(), parse_mode="HTML")
    await safe_answer_callback(callback)


# ==================== CATEGORIES ====================

@router.callback_query(F.data == "admin_add_cat")
async def cb_admin_add_cat(callback: types.CallbackQuery, state: FSMContext):
    """Начать создание категории."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    await state.set_state(AdminStates.add_cat_name)
    await edit_admin_menu(
        callback, user,
        "➕ <b>Создание категории</b>\n\n"
        "Введите название категории:",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.message(AdminStates.add_cat_name)
async def process_add_cat_name(message: types.Message, state: FSMContext):
    """Обработка названия категории."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    name = message.text.strip()
    if not name or len(name) > 100:
        await send_admin_menu(message, user, "❌ Название должно быть от 1 до 100 символов. Попробуйте снова:", reply_markup=back_to_admin_kb())
        return

    await state.update_data(cat_name=name)
    await state.set_state(AdminStates.add_cat_desc)
    await send_admin_menu(message, user, "📝 Введите описание категории (или '-' для пропуска):", reply_markup=back_to_admin_kb(), parse_mode="HTML")


@router.message(AdminStates.add_cat_desc)
async def process_add_cat_desc(message: types.Message, state: FSMContext):
    """Обработка описания категории."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    desc = message.text.strip()
    if desc == "-":
        desc = ""

    data = await state.get_data()
    cat_id = await create_category(data["cat_name"], desc)
    await state.clear()

    await send_admin_menu(
        message, user,
        f"✅ Категория создана! (ID: {cat_id})\n"
        f"📁 Название: {data['cat_name']}\n"
        f"📝 Описание: {desc or '—'}",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "admin_del_cat")
async def cb_admin_del_cat(callback: types.CallbackQuery, state: FSMContext):
    """Список категорий для удаления."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    await state.clear()
    categories = await get_categories(active_only=False)
    await edit_admin_menu(
        callback, user,
        "➖ <b>Удаление категории</b>\n\n"
        "Нажмите на категорию для удаления (❌ = неактивна):",
        reply_markup=admin_categories_kb(categories, action="delete"),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("admin_delcat_"))
async def cb_admin_delcat_confirm(callback: types.CallbackQuery):
    """Подтверждение удаления категории."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    cat_id = int(callback.data.split("_")[2])
    category = await get_category(cat_id)

    if not category:
        await safe_answer_callback(callback, "Категория не найдена", show_alert=True)
        return

    await edit_admin_menu(
        callback, user,
        f"⚠️ <b>Подтвердите удаление</b>\n\n"
        f"Категория: <b>{category['name']}</b>\n"
        f"❗ Удаление также удалит все товары и ключи в этой категории!",
        reply_markup=confirm_kb("delcat", cat_id),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("confirm_delcat_"))
async def cb_confirm_delcat(callback: types.CallbackQuery):
    """Выполнение удаления категории."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    cat_id = int(callback.data.split("_")[2])
    await delete_category(cat_id)
    await edit_admin_menu(
        callback, user,
        "✅ Категория удалена.",
        reply_markup=back_to_admin_kb()
    )
    await safe_answer_callback(callback, "Категория удалена")


# ==================== PRODUCTS ====================

@router.callback_query(F.data == "admin_add_prod")
async def cb_admin_add_prod(callback: types.CallbackQuery, state: FSMContext):
    """Начать создание товара - выбор категории."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    await state.clear()
    categories = await get_categories(active_only=True)
    if not categories:
        await edit_admin_menu(
            callback, user,
            "❌ Нет активных категорий. Сначала создайте категорию.",
            reply_markup=back_to_admin_kb()
        )
        await safe_answer_callback(callback)
        return

    await edit_admin_menu(
        callback, user,
        "➕ <b>Создание товара</b>\n\n"
        "Выберите категорию:",
        reply_markup=admin_category_select_kb(categories, "addprod"),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("admin_cat_addprod_"))
async def cb_admin_cat_addprod(callback: types.CallbackQuery, state: FSMContext):
    """Выбрана категория для товара."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    cat_id = int(callback.data.split("_")[3])
    await state.update_data(prod_cat_id=cat_id)
    await state.set_state(AdminStates.add_prod_name)

    category = await get_category(cat_id)
    await edit_admin_menu(
        callback, user,
        f"➕ <b>Создание товара в категории: {category['name']}</b>\n\n"
        "Введите название товара:",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.message(AdminStates.add_prod_name)
async def process_add_prod_name(message: types.Message, state: FSMContext):
    """Обработка названия товара."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    name = message.text.strip()
    if not name or len(name) > 200:
        await send_admin_menu(message, user, "❌ Название должно быть от 1 до 200 символов. Попробуйте снова:", reply_markup=back_to_admin_kb())
        return

    await state.update_data(prod_name=name)
    await state.set_state(AdminStates.add_prod_desc)
    await send_admin_menu(message, user, "📝 Введите описание товара (или '-' для пропуска):", reply_markup=back_to_admin_kb(), parse_mode="HTML")


@router.message(AdminStates.add_prod_desc)
async def process_add_prod_desc(message: types.Message, state: FSMContext):
    """Обработка описания товара."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    desc = message.text.strip()
    if desc == "-":
        desc = ""

    await state.update_data(prod_desc=desc)
    await state.set_state(AdminStates.add_prod_price)
    await send_admin_menu(message, user, "💰 Введите цену товара (число, например: 150 или 99.99):", reply_markup=back_to_admin_kb(), parse_mode="HTML")


@router.message(AdminStates.add_prod_price)
async def process_add_prod_price(message: types.Message, state: FSMContext):
    """Обработка цены товара."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    try:
        price = float(message.text.strip().replace(",", "."))
        if price <= 0:
            raise ValueError
    except ValueError:
        await send_admin_menu(message, user, "❌ Неверный формат цены. Введите положительное число (например: 150):", reply_markup=back_to_admin_kb())
        return

    await state.update_data(prod_price=price)
    await state.set_state(AdminStates.add_prod_photo)
    await send_admin_menu(message, user, "🖼 Отправьте фото товара (или '-' для пропуска):", reply_markup=back_to_admin_kb(), parse_mode="HTML")


@router.message(AdminStates.add_prod_photo, F.photo)
async def process_add_prod_photo(message: types.Message, state: FSMContext):
    """Обработка фото товара."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    photo = message.photo[-1]
    data = await state.get_data()

    prod_id = await create_product(
        category_id=data["prod_cat_id"],
        name=data["prod_name"],
        description=data["prod_desc"],
        price=data["prod_price"],
        image_file_id=photo.file_id
    )
    await state.clear()

    await send_admin_menu(
        message, user,
        f"✅ Товар создан! (ID: {prod_id})\n"
        f"📦 Название: {data['prod_name']}\n"
        f"💰 Цена: {data['prod_price']:.2f} {CURRENCY}\n"
        f"🖼 Фото: добавлено",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML"
    )


@router.message(AdminStates.add_prod_photo, F.text == "-")
async def process_add_prod_no_photo(message: types.Message, state: FSMContext):
    """Создание товара без фото."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    data = await state.get_data()

    prod_id = await create_product(
        category_id=data["prod_cat_id"],
        name=data["prod_name"],
        description=data["prod_desc"],
        price=data["prod_price"],
        image_file_id=None
    )
    await state.clear()

    await send_admin_menu(
        message, user,
        f"✅ Товар создан! (ID: {prod_id})\n"
        f"📦 Название: {data['prod_name']}\n"
        f"💰 Цена: {data['prod_price']:.2f} {CURRENCY}\n"
        f"🖼 Фото: без фото",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML"
    )


@router.message(AdminStates.add_prod_photo)
async def process_add_prod_invalid(message: types.Message):
    """Неверный ввод на этапе фото."""
    if not await admin_only_msg(message):
        return
    user = await get_admin_user(message)
    await send_admin_menu(message, user, "❌ Отправьте фото или '-' для пропуска.", reply_markup=back_to_admin_kb())


@router.callback_query(F.data == "admin_del_prod")
async def cb_admin_del_prod(callback: types.CallbackQuery, state: FSMContext):
    """Выбор категории для удаления товара."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    await state.clear()
    categories = await get_categories(active_only=False)
    await edit_admin_menu(
        callback, user,
        "➖ <b>Удаление товара</b>\n\n"
        "Выберите категорию:",
        reply_markup=admin_category_select_kb(categories, "delprod"),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("admin_cat_delprod_"))
async def cb_admin_cat_delprod(callback: types.CallbackQuery, state: FSMContext):
    """Список товаров категории для удаления."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    cat_id = int(callback.data.split("_")[3])
    products = await get_products(cat_id, active_only=False)
    category = await get_category(cat_id)

    await edit_admin_menu(
        callback, user,
        f"➖ <b>Удаление товара из категории: {category['name']}</b>\n\n"
        "Нажмите на товар для удаления:",
        reply_markup=admin_products_kb(products, cat_id, action="delete"),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("admin_delprod_"))
async def cb_admin_delprod_confirm(callback: types.CallbackQuery):
    """Подтверждение удаления товара."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    prod_id = int(callback.data.split("_")[2])
    product = await get_product_with_stock(prod_id)

    if not product:
        await safe_answer_callback(callback, "Товар не найден", show_alert=True)
        return

    await edit_admin_menu(
        callback, user,
        f"⚠️ <b>Подтвердите удаление</b>\n\n"
        f"Товар: <b>{product['name']}</b>\n"
        f"💰 Цена: {product['price']:.2f} {CURRENCY}\n"
        f"🔑 Ключей в наличии: {product.get('available_count', 0)}\n"
        f"❗ Удаление также удалит все ключи этого товара!",
        reply_markup=confirm_kb("delprod", prod_id),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("confirm_delprod_"))
async def cb_confirm_delprod(callback: types.CallbackQuery):
    """Выполнение удаления товара."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    prod_id = int(callback.data.split("_")[2])
    await delete_product(prod_id)
    await edit_admin_menu(
        callback, user,
        "✅ Товар удален.",
        reply_markup=back_to_admin_kb()
    )
    await safe_answer_callback(callback, "Товар удален")


# ==================== LOAD KEYS ====================

@router.callback_query(F.data == "admin_load_keys")
async def cb_admin_load_keys(callback: types.CallbackQuery, state: FSMContext):
    """Выбор категории для загрузки ключей."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    await state.clear()
    categories = await get_categories(active_only=True)
    if not categories:
        await edit_admin_menu(
            callback, user,
            "❌ Нет активных категорий.",
            reply_markup=back_to_admin_kb()
        )
        await safe_answer_callback(callback)
        return

    await edit_admin_menu(
        callback, user,
        "📥 <b>Загрузка ключей</b>\n\n"
        "Выберите категорию:",
        reply_markup=admin_category_select_kb(categories, "loadkeys"),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("admin_cat_loadkeys_"))
async def cb_admin_cat_loadkeys(callback: types.CallbackQuery, state: FSMContext):
    """Список товаров для загрузки ключей."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    cat_id = int(callback.data.split("_")[3])
    products = await get_products(cat_id, active_only=True)
    category = await get_category(cat_id)

    if not products:
        await edit_admin_menu(
            callback, user,
            f"❌ В категории «{category['name']}» нет активных товаров.",
            reply_markup=back_to_admin_kb()
        )
        await safe_answer_callback(callback)
        return

    await edit_admin_menu(
        callback, user,
        f"📥 <b>Загрузка ключей для категории: {category['name']}</b>\n\n"
        "Выберите товар:",
        reply_markup=admin_products_kb(products, cat_id, action="load_keys"),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("admin_loadkeys_"))
async def cb_admin_loadkeys_prod(callback: types.CallbackQuery, state: FSMContext):
    """Выбран товар для загрузки ключей."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    prod_id = int(callback.data.split("_")[2])
    product = await get_product_with_stock(prod_id)

    if not product:
        await safe_answer_callback(callback, "Товар не найден", show_alert=True)
        return

    await state.update_data(loadkeys_prod_id=prod_id)
    await state.set_state(AdminStates.load_keys_content)

    await edit_admin_menu(
        callback, user,
        f"📥 <b>Загрузка ключей для: {product['name']}</b>\n\n"
        f"Текущее количество: {product.get('available_count', 0)} шт.\n\n"
        "Отправьте ключи:\n"
        "• Каждый ключ с новой строки\n"
        "• Или отправьте .txt файл\n\n"
        "Пример:\n"
        "<code>KEY-12345\nKEY-67890\nKEY-ABCDE</code>",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.message(AdminStates.load_keys_content, F.text)
async def process_load_keys_text(message: types.Message, state: FSMContext):
    """Обработка ключей из текста."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    data = await state.get_data()
    prod_id = data["loadkeys_prod_id"]

    lines = message.text.strip().split("\n")
    keys = [line.strip() for line in lines if line.strip()]

    if not keys:
        await send_admin_menu(message, user, "❌ Ключи не найдены. Отправьте ключи по одному на строку.", reply_markup=back_to_admin_kb())
        return

    # Проверяем, был ли товар без ключей до загрузки
    product_before = await get_product_with_stock(prod_id)
    was_empty = product_before and product_before.get("available_count", 0) == 0

    added = await add_items(prod_id, keys)
    await state.clear()

    msg = f"✅ Загружено <b>{added}</b> ключей для товара."
    if was_empty and added > 0:
        msg += "\n🔔 Пользователи из листа ожидания уведомлены о появлении товара."

    await send_admin_menu(message, user, msg, reply_markup=back_to_admin_kb(), parse_mode="HTML")


@router.message(AdminStates.load_keys_content, F.document)
async def process_load_keys_file(message: types.Message, state: FSMContext):
    """Обработка ключей из файла."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    if not message.document.file_name.endswith(".txt"):
        await send_admin_menu(message, user, "❌ Поддерживаются только .txt файлы.", reply_markup=back_to_admin_kb())
        return

    data = await state.get_data()
    prod_id = data["loadkeys_prod_id"]

    # Проверяем, был ли товар без ключей до загрузки
    product_before = await get_product_with_stock(prod_id)
    was_empty = product_before and product_before.get("available_count", 0) == 0

    file = await message.bot.download(message.document)
    content = file.read().decode("utf-8")

    lines = content.strip().split("\n")
    keys = [line.strip() for line in lines if line.strip()]

    if not keys:
        await send_admin_menu(message, user, "❌ Файл пуст или не содержит ключей.", reply_markup=back_to_admin_kb())
        return

    added = await add_items(prod_id, keys)
    await state.clear()

    msg = f"✅ Загружено <b>{added}</b> ключей из файла."
    if was_empty and added > 0:
        msg += "\n🔔 Пользователи из листа ожидания уведомлены о появлении товара."

    await send_admin_menu(message, user, msg, reply_markup=back_to_admin_kb(), parse_mode="HTML")


@router.message(AdminStates.load_keys_content)
async def process_load_keys_invalid(message: types.Message):
    """Неверный ввод при загрузке ключей."""
    if not await admin_only_msg(message):
        return
    user = await get_admin_user(message)
    await send_admin_menu(message, user, "❌ Отправьте ключи текстом или .txt файл.", reply_markup=back_to_admin_kb())


# ==================== BROADCAST ====================

@router.callback_query(F.data == "admin_broadcast")
async def cb_admin_broadcast(callback: types.CallbackQuery, state: FSMContext):
    """Начало рассылки - выбор типа."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    await state.clear()
    await edit_admin_menu(
        callback, user,
        "📢 <b>Рассылка</b>\n\n"
        "Выберите тип сообщения:",
        reply_markup=broadcast_type_kb(),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data == "broadcast_text")
async def cb_broadcast_text(callback: types.CallbackQuery, state: FSMContext):
    """Рассылка текста."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    await state.update_data(broadcast_type="text")
    await state.set_state(AdminStates.broadcast_text)
    await edit_admin_menu(
        callback, user,
        "📝 <b>Текстовая рассылка</b>\n\n"
        "Отправьте текст сообщения (поддерживается HTML):",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.message(AdminStates.broadcast_text)
async def process_broadcast_text(message: types.Message, state: FSMContext):
    """Получение текста для рассылки."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    await state.update_data(broadcast_text=message.html_text)
    await state.set_state(AdminStates.broadcast_caption)

    total_users = await get_all_users_count()
    await send_admin_menu(
        message, user,
        f"📢 <b>Подтвердите рассылку</b>\n\n"
        f"Получателей: <b>{total_users}</b>\n\n"
        f"Текст:\n{message.html_text}",
        reply_markup=broadcast_confirm_kb(),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "broadcast_photo")
async def cb_broadcast_photo(callback: types.CallbackQuery, state: FSMContext):
    """Рассылка фото с текстом."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    await state.update_data(broadcast_type="photo")
    await state.set_state(AdminStates.broadcast_photo)
    await edit_admin_menu(
        callback, user,
        "🖼 <b>Рассылка с фото</b>\n\n"
        "Отправьте фото с подписью (поддерживается HTML в подписи):",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.message(AdminStates.broadcast_photo, F.photo)
async def process_broadcast_photo(message: types.Message, state: FSMContext):
    """Получение фото для рассылки."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    photo = message.photo[-1]
    caption = message.caption or ""

    await state.update_data(broadcast_photo=photo.file_id, broadcast_caption=caption)
    await state.set_state(AdminStates.broadcast_text)

    total_users = await get_all_users_count()
    await send_admin_menu(
        message, user,
        f"📢 <b>Подтвердите рассылку</b>\n\n"
        f"Получателей: <b>{total_users}</b>\n\n"
        f"Фото: ✅\n"
        f"Подпись:\n{caption}",
        reply_markup=broadcast_confirm_kb(),
        parse_mode="HTML"
    )


@router.message(AdminStates.broadcast_photo)
async def process_broadcast_photo_invalid(message: types.Message):
    """Неверный ввод для фото рассылки."""
    if not await admin_only_msg(message):
        return
    user = await get_admin_user(message)
    await send_admin_menu(message, user, "❌ Отправьте фото с подписью.", reply_markup=back_to_admin_kb())


@router.callback_query(F.data == "broadcast_send")
async def cb_broadcast_send(callback: types.CallbackQuery, state: FSMContext):
    """Выполнение рассылки с детальной статистикой."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    data = await state.get_data()
    broadcast_type = data.get("broadcast_type")

    users = await get_all_users()
    total_users = len(users)

    if total_users == 0:
        await edit_admin_menu(callback, user, "❌ Нет пользователей для рассылки.", reply_markup=back_to_admin_kb())
        await state.clear()
        await safe_answer_callback(callback)
        return

    sent = 0
    blocked = 0
    other_errors = 0

    await edit_admin_menu(callback, user, "📤 <b>Рассылка запущена...</b>", parse_mode="HTML")

    if broadcast_type == "text":
        text = data.get("broadcast_text", "")
        for u in users:
            try:
                await callback.bot.send_message(u["tg_id"], text, parse_mode="HTML")
                sent += 1
            except TelegramForbiddenError:
                blocked += 1
                logger.info(f"Broadcast: user {u['tg_id']} blocked the bot")
            except Exception as e:
                other_errors += 1
                logger.warning(f"Broadcast failed for {u['tg_id']}: {e}")

    elif broadcast_type == "photo":
        photo = data.get("broadcast_photo")
        caption = data.get("broadcast_caption", "")
        for u in users:
            try:
                await callback.bot.send_photo(u["tg_id"], photo, caption=caption, parse_mode="HTML")
                sent += 1
            except TelegramForbiddenError:
                blocked += 1
                logger.info(f"Broadcast: user {u['tg_id']} blocked the bot")
            except Exception as e:
                other_errors += 1
                logger.warning(f"Broadcast failed for {u['tg_id']}: {e}")

    await state.clear()
    await edit_admin_menu(
        callback, user,
        f"✅ <b>Рассылка завершена</b>\n\n"
        f"👥 Всего получателей: <b>{total_users}</b>\n"
        f"📤 Успешно доставлено: <b>{sent}</b>\n"
        f"🚫 Заблокировали бота: <b>{blocked}</b>\n"
        f"❌ Другие ошибки: <b>{other_errors}</b>",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


# ==================== GIVE BALANCE ====================

@router.callback_query(F.data == "admin_give_balance")
async def cb_admin_give_balance(callback: types.CallbackQuery, state: FSMContext):
    """Выдача баланса - ввод ID пользователя."""
    if not await admin_only(callback):
        return

    user = await get_admin_user(callback)
    await state.clear()
    await state.set_state(AdminStates.give_balance_user)
    await edit_admin_menu(
        callback, user,
        "💰 <b>Выдача баланса</b>\n\n"
        "Введите Telegram ID пользователя (узнать через @userinfobot):",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.message(AdminStates.give_balance_user)
async def process_give_balance_user(message: types.Message, state: FSMContext):
    """Обработка ID пользователя для выдачи баланса."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    try:
        tg_id = int(message.text.strip())
    except ValueError:
        await send_admin_menu(message, user, "❌ Неверный ID. Введите числовой Telegram ID:", reply_markup=back_to_admin_kb())
        return

    target_user = await get_user_by_tg_id(tg_id)
    if not target_user:
        await send_admin_menu(message, user, "❌ Пользователь не найден в базе бота.", reply_markup=back_to_admin_kb())
        return

    await state.update_data(give_balance_tg_id=tg_id, give_balance_user_id=target_user["id"])
    await state.set_state(AdminStates.give_balance_amount)

    await send_admin_menu(
        message, user,
        f"💰 <b>Выдача баланса пользователю</b>\n\n"
        f"👤 {target_user.get('first_name') or '—'} (@{target_user['username'] or '—'})\n"
        f"🆔 ID: {target_user['tg_id']}\n"
        f"💳 Текущий баланс: {target_user['balance']:.2f} {CURRENCY}\n\n"
        f"Введите сумму для начисления (может быть отрицательной для списания):",
        reply_markup=back_to_admin_kb(),
        parse_mode="HTML"
    )


@router.message(AdminStates.give_balance_amount)
async def process_give_balance_amount(message: types.Message, state: FSMContext):
    """Обработка суммы выдачи баланса."""
    if not await admin_only_msg(message):
        return

    user = await get_admin_user(message)
    try:
        amount = float(message.text.strip().replace(",", "."))
    except ValueError:
        await send_admin_menu(message, user, "❌ Неверная сумма. Введите число (например: 100 или -50):", reply_markup=back_to_admin_kb())
        return

    data = await state.get_data()
    target_user_id = data["give_balance_user_id"]

    success = await add_balance_admin(target_user_id, amount)
    await state.clear()

    if success:
        target_user = await get_user_by_id(target_user_id)
        await send_admin_menu(
            message, user,
            f"✅ Баланс изменен!\n\n"
            f"👤 Пользователь: {target_user.get('first_name') or '—'}\n"
            f"💰 Изменение: {amount:+.2f} {CURRENCY}\n"
            f"💳 Новый баланс: {target_user['balance']:.2f} {CURRENCY}",
            reply_markup=back_to_admin_kb(),
            parse_mode="HTML"
        )
    else:
        await send_admin_menu(message, user, "❌ Ошибка при изменении баланса.", reply_markup=back_to_admin_kb())