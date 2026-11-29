import logging
import html
from aiogram import Router, F, types
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext

from config import ADMIN_IDS, CURRENCY, REFERRAL_BONUS, REFERRAL_PERCENT
from database.db import (
    get_or_create_user, get_user_by_tg_id, get_categories, get_category,
    get_products, get_product_with_stock, get_user_purchases,
    get_user_referrals, process_purchase, PurchaseError, add_to_waitlist
)
from keyboards.inline import (
    main_menu_kb, categories_kb, products_kb, product_kb,
    profile_kb, history_kb, purchase_detail_kb, purchase_success_kb, referral_kb, payment_kb
)
from handlers.utils import safe_edit_or_answer, safe_answer_callback
from utils.ui import send_clean_menu, send_key_message, update_menu_in_place

logger = logging.getLogger(__name__)
router = Router()


def is_admin(tg_id: int) -> bool:
    return tg_id in ADMIN_IDS


# ==================== HELPERS ====================

async def show_main_menu_clean(callback: types.CallbackQuery, user: dict):
    """
    Показать главное меню через send_clean_menu (удаляет старое меню, отправляет новое).
    Используется при нажатии "В главное меню" из сообщения с ключом/чек.
    """
    await send_clean_menu(
        callback.bot,
        callback.message.chat.id,
        user["id"],
        f"👋 Привет, {user.get('first_name') or 'пользователь'}!\n\n"
        f"💰 Ваш баланс: <b>{user['balance']:.2f} {CURRENCY}</b>\n\n"
        f"Выберите действие:",
        reply_markup=main_menu_kb(is_admin(user["tg_id"])),
        parse_mode="HTML"
    )


async def edit_menu_in_place(
    callback: types.CallbackQuery,
    user: dict,
    text: str,
    reply_markup=None,
    parse_mode: str = "HTML"
):
    """
    Редактировать текущее меню на месте (для inline-навигации).
    Обновляет last_menu_msg_id.
    """
    msg = await safe_edit_or_answer(callback, text, reply_markup=reply_markup, parse_mode=parse_mode)
    # Обновляем last_menu_msg_id на ID текущего сообщения (после редактирования он тот же)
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


# ==================== START & MAIN MENU ====================

@router.message(CommandStart(), StateFilter("*"))
async def cmd_start(message: types.Message, state: FSMContext):
    """Команда /start с поддержкой реферального кода. Работает из любого состояния."""
    await state.clear()

    # Парсим реферальный код из deep link
    referrer_tg_id = None
    if message.text and len(message.text.split()) > 1:
        try:
            referrer_tg_id = int(message.text.split()[1])
        except (ValueError, IndexError):
            pass

    user = await get_or_create_user(
        tg_id=message.from_user.id,
        username=message.from_user.username,
        first_name=message.from_user.first_name,
        referrer_tg_id=referrer_tg_id
    )

    if referrer_tg_id and referrer_tg_id != message.from_user.id:
        # Реф. сообщение отправляется как обычно (middleware удалит /start команду пользователя)
        await message.answer(
            f"🎉 Вы пришли по реферальной ссылке!\n"
            f"После первой покупки ваш реферер получит <b>{REFERRAL_PERCENT}%</b> от суммы.",
            parse_mode="HTML"
        )

    # Отправляем главное меню через clean chat (удаляет старое меню если было)
    await send_clean_menu(
        message.bot,
        message.chat.id,
        user["id"],
        f"👋 Привет, {user.get('first_name') or 'пользователь'}!\n\n"
        f"💰 Ваш баланс: <b>{user['balance']:.2f} {CURRENCY}</b>\n\n"
        f"Выберите действие:",
        reply_markup=main_menu_kb(is_admin(user["tg_id"])),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "main_menu", StateFilter("*"))
async def cb_main_menu(callback: types.CallbackQuery, state: FSMContext):
    """Возврат в главное меню. Работает из любого состояния."""
    await state.clear()
    user = await get_user_by_tg_id(callback.from_user.id)
    if user:
        # Используем send_clean_menu чтобы удалить старое меню (включая сообщение с ключом/чеком)
        # и отправить свежее главное меню
        await show_main_menu_clean(callback, user)
    await safe_answer_callback(callback)


# ==================== CATALOG ====================

@router.callback_query(F.data == "catalog")
async def cb_catalog(callback: types.CallbackQuery, state: FSMContext):
    """Открыть каталог категорий."""
    await state.clear()
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    categories = await get_categories(active_only=True)

    if not categories:
        await edit_menu_in_place(
            callback, user,
            "📭 Категорий пока нет.\nОбратитесь к администратору.",
            reply_markup=main_menu_kb(is_admin(user["tg_id"])),
            parse_mode="HTML"
        )
        await safe_answer_callback(callback)
        return

    await edit_menu_in_place(
        callback, user,
        "🛍 <b>Каталог категорий:</b>\n\nВыберите категорию:",
        reply_markup=categories_kb(categories, page=0),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("cat_page_"))
async def cb_cat_page(callback: types.CallbackQuery):
    """Пагинация категорий."""
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    page = int(callback.data.split("_")[2])
    categories = await get_categories(active_only=True)
    await edit_menu_in_place(
        callback, user,
        "🛍 <b>Каталог категорий:</b>\n\nВыберите категорию:",
        reply_markup=categories_kb(categories, page),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("cat_"))
async def cb_category(callback: types.CallbackQuery, state: FSMContext):
    """Открыть товары категории."""
    await state.clear()
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    cat_id = int(callback.data.split("_")[1])
    category = await get_category(cat_id)

    if not category:
        await safe_answer_callback(callback, "Категория не найдена", show_alert=True)
        return

    products = await get_products(cat_id, active_only=True)

    if not products:
        await edit_menu_in_place(
            callback, user,
            f"📁 <b>{category['name']}</b>\n\n"
            f"📭 В этой категории пока нет товаров.",
            reply_markup=categories_kb(await get_categories(active_only=True), page=0),
            parse_mode="HTML"
        )
        await safe_answer_callback(callback)
        return

    await edit_menu_in_place(
        callback, user,
        f"📁 <b>{category['name']}</b>\n\n"
        f"Выберите товар:",
        reply_markup=products_kb(products, cat_id, page=0),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("prod_page_"))
async def cb_prod_page(callback: types.CallbackQuery):
    """Пагинация товаров."""
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    parts = callback.data.split("_")
    cat_id = int(parts[2])
    page = int(parts[3])
    products = await get_products(cat_id, active_only=True)
    await edit_menu_in_place(
        callback, user,
        f"📁 <b>Товары категории</b>\n\nВыберите товар:",
        reply_markup=products_kb(products, cat_id, page),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


# ==================== PRODUCT ====================

@router.callback_query(F.data.startswith("prod_"))
async def cb_product(callback: types.CallbackQuery):
    """Показать карточку товара."""
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    prod_id = int(callback.data.split("_")[1])
    product = await get_product_with_stock(prod_id)

    if not product:
        await safe_answer_callback(callback, "Товар не найден", show_alert=True)
        return

    cat_id = product["category_id"]
    available = product.get("available_count", 0)

    text = (
        f"📦 <b>{product['name']}</b>\n\n"
        f"{product['description'] or 'Описание отсутствует'}\n\n"
        f"💰 Цена: <b>{product['price']:.2f} {CURRENCY}</b>\n"
        f"🔑 В наличии: <b>{available}</b> шт."
    )

    # Если есть фото, пробуем отправить фото-меню
    if product.get("image_file_id"):
        try:
            await callback.message.delete()
            sent = await callback.message.answer_photo(
                photo=product["image_file_id"],
                caption=text,
                reply_markup=product_kb(prod_id, available, cat_id),
                parse_mode="HTML"
            )
            # Обновляем last_menu_msg_id на ID нового фото-сообщения
            await update_menu_in_place(
                callback.bot,
                callback.message.chat.id,
                user["id"],
                sent.message_id,
                text,
                reply_markup=product_kb(prod_id, available, cat_id),
                parse_mode="HTML"
            )
            await safe_answer_callback(callback)
            return
        except Exception as e:
            logger.warning(f"Failed to send photo: {e}")

    await edit_menu_in_place(
        callback, user,
        text,
        reply_markup=product_kb(prod_id, available, cat_id),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("notify_"))
async def cb_notify_available(callback: types.CallbackQuery):
    """Добавить пользователя в лист ожидания товара."""
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    prod_id = int(callback.data.split("_")[1])
    product = await get_product_with_stock(prod_id)
    if not product:
        await safe_answer_callback(callback, "Товар не найден", show_alert=True)
        return

    # Проверяем наличие на момент нажатия
    available = product.get("available_count", 0)
    if available > 0:
        # Товар уже в наличии — показываем актуальную карточку
        cat_id = product["category_id"]
        text = (
            f"📦 <b>{product['name']}</b>\n\n"
            f"{product['description'] or 'Описание отсутствует'}\n\n"
            f"💰 Цена: <b>{product['price']:.2f} {CURRENCY}</b>\n"
            f"🔑 В наличии: <b>{available}</b> шт."
        )
        if product.get("image_file_id"):
            try:
                await callback.message.delete()
                sent = await callback.message.answer_photo(
                    photo=product["image_file_id"],
                    caption=text,
                    reply_markup=product_kb(prod_id, available, cat_id),
                    parse_mode="HTML"
                )
                await update_menu_in_place(
                    callback.bot,
                    callback.message.chat.id,
                    user["id"],
                    sent.message_id,
                    text,
                    reply_markup=product_kb(prod_id, available, cat_id),
                    parse_mode="HTML"
                )
                await safe_answer_callback(callback, f"✅ Товар появился в наличии! ({available} шт.)", show_alert=True)
                return
            except Exception as e:
                logger.warning(f"Failed to send photo: {e}")

        await edit_menu_in_place(
            callback, user,
            text,
            reply_markup=product_kb(prod_id, available, cat_id),
            parse_mode="HTML"
        )
        await safe_answer_callback(callback, f"✅ Товар появился в наличии! ({available} шт.)", show_alert=True)
        return

    # Товар всё ещё недоступен — добавляем в лист ожидания
    added = await add_to_waitlist(user["id"], prod_id)

    if added:
        await safe_answer_callback(callback, "✅ Мы напишем вам, как только товар снова появится в наличии!", show_alert=True)
    else:
        await safe_answer_callback(callback, "ℹ️ Вы уже в списке ожидания на этот товар", show_alert=True)


# ==================== PURCHASE ====================

@router.callback_query(F.data.startswith("buy_"))
async def cb_buy(callback: types.CallbackQuery):
    """Обработка покупки товара."""
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    prod_id = int(callback.data.split("_")[1])
    product = await get_product_with_stock(prod_id)
    if not product or not product.get("available_count", 0):
        await safe_answer_callback(callback, "❌ Товар закончился или недоступен", show_alert=True)
        return

    if user["balance"] < product["price"]:
        await safe_answer_callback(
            callback,
            f"❌ Недостаточно средств!\nНужно: {product['price']:.2f} {CURRENCY}\n"
            f"На балансе: {user['balance']:.2f} {CURRENCY}",
            show_alert=True
        )
        return

    # Атомарная покупка
    try:
        product, item = await process_purchase(user["id"], prod_id)
    except PurchaseError as e:
        await safe_answer_callback(callback, f"❌ {e}", show_alert=True)
        return
    except Exception as e:
        logger.exception(f"Purchase error for user {user['id']}, product {prod_id}")
        await safe_answer_callback(callback, "❌ Произошла ошибка при покупке. Попробуйте снова.", show_alert=True)
        return

    # Успешная покупка — отправляем ключ ОТДЕЛЬНЫМ сообщением (send_key_message),
    # НЕ обновляя last_menu_msg_id, чтобы ключ остался в чате при возврате в меню
    await send_key_message(
        callback.bot,
        callback.message.chat.id,
        user["id"],
        f"✅ <b>Покупка успешна!</b>\n\n"
        f"📦 Товар: {product['name']}\n"
        f"💰 Списано: {product['price']:.2f} {CURRENCY}\n"
        f"💳 Новый баланс: {user['balance'] - product['price']:.2f} {CURRENCY}\n\n"
        f"🔑 <b>Ваш ключ:</b>\n<code>{item['content']}</code>\n\n"
        f"💡 Ключ также доступен в 📦 Истории заказов",
        reply_markup=purchase_success_kb(product["category_id"]),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback, "✅ Покупка успешна!")


# ==================== PROFILE ====================

@router.callback_query(F.data == "profile")
async def cb_profile(callback: types.CallbackQuery, state: FSMContext):
    """Профиль пользователя."""
    await state.clear()
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    referrals = await get_user_referrals(user["id"])

    text = (
        f"👤 <b>Профиль</b>\n\n"
        f"🆔 ID: <code>{user['tg_id']}</code>\n"
        f"👤 Имя: {user.get('first_name') or '—'}\n"
        f"🔗 Username: @{user['username'] or '—'}\n\n"
        f"💰 Баланс: <b>{user['balance']:.2f} {CURRENCY}</b>\n\n"
        f"👥 Рефералов: <b>{len(referrals)}</b>\n"
        f"💵 Заработано с рефералов: <b>{user.get('total_earned', 0):.2f} {CURRENCY}</b>"
    )

    await edit_menu_in_place(callback, user, text, reply_markup=profile_kb(), parse_mode="HTML")
    await safe_answer_callback(callback)


# ==================== HISTORY ====================

@router.callback_query(F.data == "history")
async def cb_history(callback: types.CallbackQuery, state: FSMContext):
    """История заказов."""
    await state.clear()
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    purchases = await get_user_purchases(user["id"])

    if not purchases:
        await edit_menu_in_place(
            callback, user,
            "📦 <b>История заказов</b>\n\n"
            "📭 У вас пока нет покупок.",
            reply_markup=main_menu_kb(is_admin(user["tg_id"])),
            parse_mode="HTML"
        )
        await safe_answer_callback(callback)
        return

    await edit_menu_in_place(
        callback, user,
        "📦 <b>История заказов</b>\n\nНажмите на заказ для просмотра ключа:",
        reply_markup=history_kb(purchases, page=0),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("hist_page_"))
async def cb_hist_page(callback: types.CallbackQuery):
    """Пагинация истории."""
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    page = int(callback.data.split("_")[2])
    purchases = await get_user_purchases(user["id"])
    await edit_menu_in_place(
        callback, user,
        "📦 <b>История заказов</b>\n\nНажмите на заказ для просмотра ключа:",
        reply_markup=history_kb(purchases, page),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("pur_"))
async def cb_purchase_detail(callback: types.CallbackQuery):
    """Детали покупки с ключом."""
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    pur_id = int(callback.data.split("_")[1])
    from database.db import get_purchase
    purchase = await get_purchase(pur_id)

    if not purchase or purchase["user_id"] != user["id"]:
        await safe_answer_callback(callback, "Покупка не найдена", show_alert=True)
        return

    text = (
        f"📦 <b>Детали заказа #{purchase['id']}</b>\n\n"
        f"📦 Товар: {html.escape(str(purchase['product_name']))}\n"
        f"💰 Сумма: {purchase['amount']:.2f} {CURRENCY}\n"
        f"📅 Дата: {purchase['created_at']}\n\n"
    )

    if purchase.get("item_content"):
        safe_key = html.escape(purchase['item_content'])
        text += f"🔑 <b>Ключ:</b>\n<code>{safe_key}</code>"
    else:
        text += "🔑 Ключ недоступен (возможно, товар был без автовыдачи)"

    await edit_menu_in_place(
        callback, user,
        text,
        reply_markup=purchase_detail_kb(pur_id),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


# ==================== REFERRAL ====================

@router.callback_query(F.data == "referral")
async def cb_referral(callback: types.CallbackQuery, state: FSMContext):
    """Реферальная система."""
    await state.clear()
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    from aiogram import Bot
    bot: Bot = callback.bot
    bot_info = await bot.get_me()
    bot_username = bot_info.username

    referrals = await get_user_referrals(user["id"])

    text = (
        f"👥 <b>Реферальная система</b>\n\n"
        f"🔗 Ваша ссылка:\n"
        f"<code>https://t.me/{bot_username}?start={user['tg_id']}</code>\n\n"
        f"📊 Статистика:\n"
        f"• Привлечено рефералов: <b>{len(referrals)}</b>\n"
        f"• Заработано: <b>{user.get('total_earned', 0):.2f} {CURRENCY}</b>\n\n"
        f"💡 Условия:\n"
        f"• За каждого привлеченного пользователя: <b>{REFERRAL_BONUS} {CURRENCY}</b>\n"
        f"• От каждой покупки реферала: <b>{REFERRAL_PERCENT}%</b>"
    )

    await edit_menu_in_place(callback, user, text, reply_markup=referral_kb(bot_username, user["tg_id"]), parse_mode="HTML")
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("copy_ref_"))
async def cb_copy_ref(callback: types.CallbackQuery):
    """Копирование реферальной ссылки (просто показываем уведомление)."""
    await safe_answer_callback(callback, "Ссылка выше — нажмите и удерживайте для копирования", show_alert=True)


# ==================== TOPUP (redirect to payment handler) ====================

@router.callback_query(F.data == "topup")
async def cb_topup(callback: types.CallbackQuery, state: FSMContext):
    """Перенаправление к пополнению баланса."""
    await state.clear()
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "Пользователь не найден", show_alert=True)
        return

    await edit_menu_in_place(
        callback, user,
        f"💳 <b>Пополнение баланса</b>\n\n"
        f"Текущий баланс: <b>{user['balance']:.2f} {CURRENCY}</b>\n\n"
        f"Выберите способ пополнения:",
        reply_markup=payment_kb(),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)