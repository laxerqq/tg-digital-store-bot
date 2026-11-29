import logging
from aiogram import Router, F, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import LabeledPrice, PreCheckoutQuery, SuccessfulPayment

from config import ADMIN_IDS, CURRENCY, STARS_PROVIDER_TOKEN
from database.db import get_user_by_tg_id, add_balance_admin, create_pending_payment, delete_pending_payment
from keyboards.inline import payment_kb, stars_amounts_kb, profile_kb
from handlers.utils import safe_edit_or_answer, safe_answer_callback
from utils.ui import send_clean_menu, send_key_message, update_menu_in_place

logger = logging.getLogger(__name__)
router = Router()


# ==================== FSM STATES ====================

class PaymentStates(StatesGroup):
    stars_amount = State()


# ==================== HELPERS ====================

async def get_user_or_alert(callback: types.CallbackQuery):
    """Получить пользователя или показать алерт."""
    user = await get_user_by_tg_id(callback.from_user.id)
    if not user:
        await safe_answer_callback(callback, "❌ Пользователь не найден", show_alert=True)
    return user


async def edit_payment_menu(callback: types.CallbackQuery, user: dict, text: str, reply_markup=None, parse_mode: str = "HTML"):
    """Редактировать меню пополнения на месте, обновляя last_menu_msg_id."""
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


# ==================== TOPUP MENU ====================

@router.callback_query(F.data == "topup")
async def cb_topup(callback: types.CallbackQuery, state: FSMContext):
    """Меню пополнения баланса."""
    await state.clear()
    user = await get_user_or_alert(callback)
    if not user:
        return

    await edit_payment_menu(
        callback, user,
        f"💳 <b>Пополнение баланса</b>\n\n"
        f"Текущий баланс: <b>{user['balance']:.2f} {CURRENCY}</b>\n\n"
        f"Выберите способ пополнения:",
        reply_markup=payment_kb(),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


# ==================== TELEGRAM STARS ====================

@router.callback_query(F.data == "pay_stars")
async def cb_pay_stars(callback: types.CallbackQuery, state: FSMContext):
    """Выбор суммы для оплаты Stars."""
    user = await get_user_or_alert(callback)
    if not user:
        return

    await state.set_state(PaymentStates.stars_amount)
    await edit_payment_menu(
        callback, user,
        "⭐ <b>Оплата Telegram Stars</b>\n\n"
        "Выберите сумму для пополнения:\n"
        "<i>1 Star ≈ 1-2 рубля (курс устанавливает Telegram)</i>",
        reply_markup=stars_amounts_kb(),
        parse_mode="HTML"
    )
    await safe_answer_callback(callback)


@router.callback_query(F.data.startswith("stars_"), PaymentStates.stars_amount)
async def cb_stars_amount(callback: types.CallbackQuery, state: FSMContext):
    """Создание инвойса для Stars."""
    user = await get_user_or_alert(callback)
    if not user:
        return

    try:
        stars_amount = int(callback.data.split("_")[1])
    except (ValueError, IndexError):
        await safe_answer_callback(callback, "❌ Неверная сумма", show_alert=True)
        return

    if stars_amount < 1:
        await safe_answer_callback(callback, "❌ Минимальная сумма: 1 Star", show_alert=True)
        return

    # Создаем инвойс для Telegram Stars
    prices = [LabeledPrice(label=f"Пополнение баланса ({stars_amount} ⭐)", amount=stars_amount)]
    payload = f"stars_topup_{user['id']}_{stars_amount}"

    try:
        await callback.bot.send_invoice(
            chat_id=callback.from_user.id,
            title="Пополнение баланса",
            description=f"Пополнение на {stars_amount} Telegram Stars",
            payload=payload,
            provider_token=STARS_PROVIDER_TOKEN,  # Пусто для Stars
            currency="XTR",  # Telegram Stars currency
            prices=prices,
            start_parameter=f"topup_{stars_amount}",
        )
        # Записываем ожидаемый платеж для напоминаний (product_id=None для пополнения баланса)
        await create_pending_payment(user["id"], None, "stars", payload)

        await edit_payment_menu(
            callback, user,
            f"⭐ <b>Инвойс отправлен</b>\n\n"
            f"Оплатите {stars_amount} Stars в открывшемся окне.",
            reply_markup=payment_kb(),
            parse_mode="HTML"
        )
    except Exception as e:
        logger.error(f"Failed to send invoice: {e}")
        await edit_payment_menu(
            callback, user,
            "❌ Не удалось создать инвойс. Попробуйте позже или обратитесь к администратору.",
            reply_markup=payment_kb()
        )

    await safe_answer_callback(callback)


@router.pre_checkout_query()
async def process_pre_checkout(pre_checkout: PreCheckoutQuery):
    """Обработка предварительной проверки платежа."""
    # Проверяем payload
    if not pre_checkout.invoice_payload.startswith("stars_topup_"):
        await pre_checkout.answer(ok=False, error_message="Неверный платеж")
        return

    # Все ок
    await pre_checkout.answer(ok=True)


@router.message(F.successful_payment)
async def process_successful_payment(message: types.Message):
    """Обработка успешного платежа Stars."""
    payment: SuccessfulPayment = message.successful_payment

    if not payment.invoice_payload.startswith("stars_topup_"):
        return

    # Парсим payload: stars_topup_{user_id}_{stars_amount}
    try:
        _, _, user_id_str, stars_str = payment.invoice_payload.split("_")
        user_id = int(user_id_str)
        stars_amount = int(stars_str)
    except (ValueError, IndexError):
        logger.error(f"Invalid payload: {payment.invoice_payload}")
        await message.answer("❌ Ошибка обработки платежа. Обратитесь к администратору.")
        return

    # Начисляем баланс (1 Star = 1 единице валюты, можно настроить курс)
    # Здесь используем 1:1, но можно умножить на курс
    currency_amount = stars_amount

    success = await add_balance_admin(user_id, currency_amount)

    # Удаляем запись об ожидаемом платеже
    await delete_pending_payment(user_id, None, payment.invoice_payload)

    if success:
        user = await get_user_by_tg_id(user_id)
        # Используем send_key_message чтобы чек об оплате остался в чате
        # при следующем нажатии "В главное меню"
        await send_key_message(
            message.bot,
            message.chat.id,
            user["id"],
            f"✅ <b>Пополнение успешно!</b>\n\n"
            f"⭐ Оплачено: {stars_amount} Stars\n"
            f"💰 Начислено: {currency_amount:.2f} {CURRENCY}\n"
            f"💳 Новый баланс: {user['balance']:.2f} {CURRENCY}",
            reply_markup=profile_kb(),
            parse_mode="HTML"
        )
    else:
        await message.answer(
            "❌ Платеж прошел, но не удалось зачислить средства. Обратитесь к администратору."
        )


# ==================== ADMIN: MANUAL TOPUP FOR USER ====================

# Эта функция используется из admin.py через add_balance_admin
# Здесь можно добавить дополнительные хендлеры при необходимости