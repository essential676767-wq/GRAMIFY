import asyncio
from datetime import datetime, timedelta, timezone

import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo

from app.config import BOT_TOKEN, ADMIN_TELEGRAM_ID, APP_BASE_URL, TON_RECEIVER_WALLET
from app.db import db, init_db
from app.payments import stats, create_payment, verify_payment
from app.subscriptions import activate_subscription

PLANS = {
    'STARTER': {'usd': 9, 'title': 'STARTER', 'features': '1 магазин · 300 счетов/мес. · 100 лидов'},
    'PRO': {'usd': 19, 'title': 'PRO', 'features': '5 магазинов · 3 000 счетов/мес. · 1 000 лидов · API'},
    'BUSINESS': {'usd': 49, 'title': 'BUSINESS', 'features': '20 магазинов · 15 000 счетов/мес. · 10 000 лидов · команда'},
}


def home_keyboard():
    rows = [
        [InlineKeyboardButton(text='💎 Тарифы и подписка', callback_data='menu:plans')],
        [InlineKeyboardButton(text='📊 Мой аккаунт', callback_data='menu:account')],
    ]
    if APP_BASE_URL.startswith('https://'):
        rows.append([InlineKeyboardButton(text='🚀 Открыть GRAMIFY', web_app=WebAppInfo(url=APP_BASE_URL))])
    rows.append([InlineKeyboardButton(text='❓ Помощь', callback_data='menu:help')])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def plans_keyboard():
    rows = [[InlineKeyboardButton(text=f"{p['title']} — ${p['usd']}/мес.", callback_data=f"plan:{key}")] for key, p in PLANS.items()]
    rows.append([InlineKeyboardButton(text='⬅️ Главное меню', callback_data='menu:home')])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def ton_usd_price():
    # Public spot quote; no API key or wallet access is required.
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get('https://api.coingecko.com/api/v3/simple/price', params={'ids': 'the-open-network', 'vs_currencies': 'usd'})
        r.raise_for_status()
        price = float(r.json()['the-open-network']['usd'])
        if price <= 0:
            raise ValueError('Invalid TON quote')
        return price


async def run_bot():
    if not BOT_TOKEN or 'PASTE_' in BOT_TOKEN:
        print('BOT_TOKEN missing; bot disabled')
        return
    init_db()
    bot = Bot(BOT_TOKEN)
    dp = Dispatcher()

    @dp.message(Command('start', 'menu'))
    async def start(m: Message):
        await m.answer(
            '✨ <b>GRAMIFY</b>\nПлатформа для TON-платежей, магазинов и лидов.\n\nВыбери нужный раздел:',
            reply_markup=home_keyboard(), parse_mode='HTML'
        )

    @dp.callback_query(F.data == 'menu:home')
    async def menu_home(q: CallbackQuery):
        await q.message.edit_text('✨ <b>GRAMIFY</b>\nВыбери нужный раздел:', reply_markup=home_keyboard(), parse_mode='HTML')
        await q.answer()

    @dp.callback_query(F.data == 'menu:plans')
    async def menu_plans(q: CallbackQuery):
        text = '💎 <b>Тарифы GRAMIFY</b>\n\n'
        for p in PLANS.values():
            text += f"<b>{p['title']} — ${p['usd']}/мес.</b>\n{p['features']}\n\n"
        text += 'Выбери тариф, чтобы получить счёт на оплату в TON. Подписка активируется после проверки транзакции в блокчейне.'
        await q.message.edit_text(text, reply_markup=plans_keyboard(), parse_mode='HTML')
        await q.answer()

    @dp.callback_query(F.data.startswith('plan:'))
    async def choose_plan(q: CallbackQuery):
        plan = q.data.split(':', 1)[1]
        if plan not in PLANS:
            await q.answer('Неизвестный тариф', show_alert=True)
            return
        await q.answer('Получаю текущий курс TON…')
        try:
            ton_price = await ton_usd_price()
            usd = PLANS[plan]['usd']
            amount_ton = round(usd / ton_price, 4)
            invoice = create_payment(str(q.from_user.id), f'subscription:{plan}', amount_ton, TON_RECEIVER_WALLET)
        except Exception:
            await q.message.answer('Не удалось получить курс TON или создать счёт. Попробуй ещё раз через минуту.')
            return
        text = (
            f"🧾 <b>Счёт на подписку {plan}</b>\n\n"
            f"Стоимость: <b>${usd} / 30 дней</b>\n"
            f"Курс TON: ${ton_price:.4f}\n"
            f"К оплате: <b>{amount_ton} TON</b>\n\n"
            f"Кошелёк получателя:\n<code>{invoice['wallet']}</code>\n\n"
            f"Комментарий к переводу (обязательно):\n<code>{invoice['memo']}</code>\n\n"
            'Нажми «Оплатить TON», отправь точную сумму с комментарием, затем нажми «Проверить оплату». Не удаляй комментарий.'
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text='💸 Оплатить TON', url=invoice['payment_link'])],
            [InlineKeyboardButton(text='🔎 Проверить оплату', callback_data=f"payment:check:{invoice['id']}:{plan}")],
            [InlineKeyboardButton(text='⬅️ К тарифам', callback_data='menu:plans')],
        ])
        await q.message.answer(text, reply_markup=kb, parse_mode='HTML')

    @dp.callback_query(F.data.startswith('payment:check:'))
    async def check_subscription(q: CallbackQuery):
        try:
            _, _, payment_id_s, plan = q.data.split(':', 3)
            payment_id = int(payment_id_s)
        except (ValueError, TypeError):
            await q.answer('Некорректный счёт', show_alert=True)
            return
        if plan not in PLANS:
            await q.answer('Неизвестный тариф', show_alert=True)
            return
        with db() as c:
            row = c.execute('SELECT * FROM payments WHERE id=? AND telegram_id=?', (payment_id, str(q.from_user.id))).fetchone()
            payment = dict(row) if row else None
        if not payment or payment['purpose'] != f'subscription:{plan}':
            await q.answer('Счёт не найден', show_alert=True)
            return
        if payment['status'] == 'paid':
            await q.message.answer('✅ Этот счёт уже оплачен. Подписка обработана.')
            await q.answer()
            return
        ok, detail = await verify_payment(payment)
        if not ok:
            await q.answer('Платёж пока не найден. Подожди подтверждения и проверь снова.', show_alert=True)
            return
        activate_subscription(str(q.from_user.id), plan, payment_id, detail)
        await q.message.answer(f'🎉 <b>Подписка {plan} активирована на 30 дней!</b>\nПлатёж подтверждён в сети TON.\nТранзакция: <code>{detail}</code>', parse_mode='HTML')
        await q.answer('Оплата подтверждена!')

    @dp.callback_query(F.data == 'menu:account')
    async def account(q: CallbackQuery):
        with db() as c:
            row = c.execute('SELECT plan,status,expires_at FROM subscriptions WHERE telegram_id=?', (str(q.from_user.id),)).fetchone()
        if row and row['status'] == 'active':
            text = f"📊 <b>Мой аккаунт</b>\nТариф: <b>{row['plan']}</b>\nСтатус: активна\nДействует до: <code>{row['expires_at']}</code>"
        else:
            text = '📊 <b>Мой аккаунт</b>\nАктивной подписки пока нет. Выбери тариф, чтобы подключить GRAMIFY.'
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='💎 Выбрать тариф', callback_data='menu:plans')], [InlineKeyboardButton(text='⬅️ Главное меню', callback_data='menu:home')]])
        await q.message.edit_text(text, reply_markup=kb, parse_mode='HTML')
        await q.answer()

    @dp.callback_query(F.data == 'menu:help')
    async def help_menu(q: CallbackQuery):
        await q.message.edit_text('❓ <b>Помощь GRAMIFY</b>\n\n/start — главное меню\n/metan — панель владельца\n\nПо вопросам оплаты: сначала выбери тариф, переведи точную сумму TON с указанным комментарием и проверь оплату кнопкой под счётом.', reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text='⬅️ Главное меню', callback_data='menu:home')]]), parse_mode='HTML')
        await q.answer()

    @dp.message(Command('metan'))
    async def metan(m: Message):
        if not ADMIN_TELEGRAM_ID or str(m.from_user.id) != str(ADMIN_TELEGRAM_ID):
            await m.answer('⛔ Доступ запрещён.')
            return
        s = stats()
        with db() as c:
            subs = c.execute("SELECT COUNT(*) FROM subscriptions WHERE status='active'").fetchone()[0]
        await m.answer('🛠 <b>GRAMIFY ADMIN</b>\n\n'
            f"Магазинов: {s['merchants']}\nСчётов: {s['payments']}\nОжидают: {s['pending']}\nОплачено: {s['paid']}\nЛидов: {s['leads']}\nАктивных подписок: {subs}", parse_mode='HTML')

    await dp.start_polling(bot)
