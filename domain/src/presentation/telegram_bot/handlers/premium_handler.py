# src/presentation/telegram_bot/handlers/payment_handlers.py
from aiogram import Router, Bot
from aiogram.types import PreCheckoutQuery, Message, LabeledPrice
from aiogram.filters import Command
from src.infrastructure.repository.mariadb.user_repo import MariaUserRepository
from src.infrastructure.logging.logger_setup import *
from datetime import datetime, timedelta
from shared import UserFull, User

router = Router()
repository = MariaUserRepository()


@router.pre_checkout_query()
async def pre_checkout_handler(pre_checkout_query: PreCheckoutQuery, bot: Bot):
    try:
        # Всегда подтверждаем pre-checkout запрос :cite[6]
        await bot.answer_pre_checkout_query(pre_checkout_query.id, ok=True)
    except Exception as e:
        error(f"Ошибка при pre-checkout: {e}")
        await bot.answer_pre_checkout_query(pre_checkout_query.id, ok=False,
                                            error_message="Произошла ошибка при обработке платежа")


@router.message(Command(commands=['paysupport']))
async def pay_support_handler(message: Message):
    support_text = (
        "Если у вас возникли проблемы с оплатой или вам нужен возврат средств, "
        "пожалуйста, свяжитесь с поддержкой через @username_support. "
        "Возврат средств возможен в течение 14 дней с момента оплаты."
    )
    await message.answer(support_text)