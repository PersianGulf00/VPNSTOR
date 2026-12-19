from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy import select, func
from app.bot.keyboards import main_menu, back
from app.core.config import settings
from app.db.base import Session
from app.db.models import User, Category, Product, Order, DepositRequest, WithdrawalRequest, LedgerEntry, LedgerAccount, LedgerTransaction, Ticket, ActivityLog
from app.services.shop import (ensure_user, create_order, pay_wallet, cancel_order, wallet_balance,
    request_deposit, add_ticket, request_withdrawal, ShopError)
from app.services.settings import get_setting
router=Router()
async def menu_for_telegram_user(telegram_id:int):
    kb=await main_menu()
    from app.bot.admin_panel import admin_role
    if await admin_role(telegram_id):
        kb.inline_keyboard.append([InlineKeyboardButton(text="🛠 پنل مدیریت",callback_data="adm:home",style="primary")])
    return kb
async def notify_admins(bot,text:str):
    for admin_id in settings.admins:
        try: await bot.send_message(admin_id,text)
        except Exception: pass
class Flow(StatesGroup):
    recipient=State(); deposit=State(); withdraw_amount=State(); withdraw_destination=State(); ticket_subject=State(); ticket_message=State()

@router.message(CommandStart())
async def start(message:Message,state):
    await state.clear()
    ref=message.text.split(maxsplit=1)[1] if len(message.text.split(maxsplit=1))>1 else ""
    async with Session.begin() as s:
        user=await s.scalar(select(User).where(User.telegram_id==message.from_user.id))
        if user is None:
            referrer=await s.scalar(select(User).where(User.referral_code==ref)) if ref else None
            if referrer and referrer.telegram_id==message.from_user.id: referrer=None
            user=User(telegram_id=message.from_user.id,username=message.from_user.username,referrer_id=referrer.id if referrer else None)
            s.add(user);await s.flush()
            s.add(ActivityLog(actor=f"telegram:{message.from_user.id}",action="user.register",object_type="user",object_id=str(user.id),data={"referrer_id":user.referrer_id}))
        elif user.blocked:
            await message.answer("دسترسی شما به فروشگاه مسدود شده است.");return
    shop_name=await get_setting("shop_name",settings.shop_name);welcome=await get_setting("welcome_message",f"به {shop_name} خوش آمدید.\nاز منو خدمات مورد نیاز را انتخاب کنید:")
    await message.answer(welcome,reply_markup=await menu_for_telegram_user(message.from_user.id))
@router.callback_query(F.data=="home")
async def home(q:CallbackQuery):
    shop_name=await get_setting("shop_name",settings.shop_name);welcome=await get_setting("welcome_message",f"به {shop_name} خوش آمدید.\nاز منو خدمات مورد نیاز را انتخاب کنید:")
    await q.message.edit_text(welcome,reply_markup=await menu_for_telegram_user(q.from_user.id));await q.answer()
@router.callback_query(F.data.startswith("menu:"))
async def menu(q:CallbackQuery,state):
    key=q.data.split(":",1)[1]
    if key in {"shop","premium","stars","ton","nft","gifts","account","star_services"}:
        async with Session() as s:
            cat_key={"premium":"premium","stars":"stars","star_services":"stars","ton":"ton","nft":"nft","gifts":"gifts","account":"digital"}.get(key)
            stmt=select(Product).where(Product.active.is_(True)).order_by(Product.id)
            if cat_key and key!="shop": stmt=stmt.join(Category).where(Category.key==cat_key)
            products=(await s.scalars(stmt)).all()
        kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"{p.title} · {p.price_minor:,} {p.currency if hasattr(p,'currency') else 'واحد خرد'}",callback_data=f"buy:{p.id}")] for p in products])
        if not products: text="در این دسته محصول فعالی نیست. برای TON یا NFT، محصول دستی باید توسط مدیر تعریف شود؛ تأیید بلاکچین و قیمت لحظه‌ای بدون سرویس معتبر فعال نیست."
        else: text="🛍 محصول را انتخاب کنید. قیمت از کاتالوگ ثبت‌شده خوانده می‌شود؛ پرداخت از کیف پول داخلی انجام می‌گیرد."
        kb.inline_keyboard.append([InlineKeyboardButton(text="⬅️ بازگشت",callback_data="home")])
        await q.message.edit_text(text,reply_markup=kb)
    elif key=="orders":
        async with Session() as s:
            u=await s.scalar(select(User).where(User.telegram_id==q.from_user.id)); rows=(await s.scalars(select(Order).where(Order.user_id==u.id).order_by(Order.id.desc()).limit(10))).all() if u else []
        kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"{o.tracking_code} · {o.status} · {o.amount_minor:,}",callback_data=f"order:{o.id}")] for o in rows]+[[InlineKeyboardButton(text="⬅️ بازگشت",callback_data="home")]])
        await q.message.edit_text("📜 سفارش‌های من" if rows else "سفارشی ثبت نشده است.",reply_markup=kb)
    elif key=="transactions":
        async with Session() as s:
            u=await s.scalar(select(User).where(User.telegram_id==q.from_user.id))
            rows=(await s.execute(select(LedgerEntry.amount_minor,LedgerTransaction.reference,LedgerTransaction.created_at).join(LedgerAccount,LedgerEntry.account_id==LedgerAccount.id).join(LedgerTransaction,LedgerEntry.transaction_id==LedgerTransaction.id).where(LedgerAccount.owner_type=="user",LedgerAccount.owner_id==str(u.id)).order_by(LedgerEntry.id.desc()).limit(15))).all() if u else []
        text="\n".join(f"{r.reference}: {r.amount_minor:+,} · {r.created_at:%Y-%m-%d}" for r in rows) or "گردشی ثبت نشده است."
        await q.message.edit_text("📋 گردش مالی اخیر\n"+text,reply_markup=back())
    elif key=="wallet":
        async with Session() as s:
            u=await s.scalar(select(User).where(User.telegram_id==q.from_user.id));bal=await wallet_balance(s,u.id) if u else 0
        await q.message.edit_text(f"💼 موجودی قابل استفاده: {bal:,} واحد خرد\nموجودی از دفترکل محاسبه می‌شود.",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📋 گردش کیف پول",callback_data="transactions")],[InlineKeyboardButton(text="⬅️ بازگشت",callback_data="home")]]))
    elif key=="deposit":
        await state.set_state(Flow.deposit);await q.message.answer("مبلغ افزایش موجودی را به واحد خرد وارد کنید (حداقل ۱۰٬۰۰۰). پس از انتقال واقعی، مدیر وصول را بررسی می‌کند. /cancel برای لغو.")
    elif key=="withdraw":
        await state.set_state(Flow.withdraw_amount);await q.message.answer("مبلغ برداشت به واحد خرد را وارد کنید (حداقل ۱۰٬۰۰۰). موجودی تا بررسی مدیر مسدود می‌شود. /cancel برای لغو.")
    elif key=="support":
        await state.set_state(Flow.ticket_subject);await q.message.answer("موضوع تیکت را وارد کنید. /cancel برای لغو.")
    elif key=="referral":
        async with Session() as s:
            u=await s.scalar(select(User).where(User.telegram_id==q.from_user.id));count=await s.scalar(select(func.count(User.id)).where(User.referrer_id==u.id)) if u else 0
            bot=await q.bot.get_me();link=f"https://t.me/{bot.username}?start={u.referral_code}" if u else ""
            total=await wallet_balance(s,u.id) if u else 0
        await q.message.edit_text(f"لینک دعوت: {link}\nتعداد دعوت‌شده‌ها: {count}\nپاداش ۵٪ از اولین خرید واجد شرایط، در دفترکل ثبت می‌شود. موجودی کیف پول: {total:,}",reply_markup=back())
    elif key=="help": await q.message.edit_text("راهنما: پرداخت خرید تنها از موجودی ثبت‌شده در دفترکل است. واریز و برداشت با بررسی مدیر انجام می‌شود. تراکنش TON و تحویل خودکار بدون API معتبر غیرفعال است.",reply_markup=back())
    else: await q.message.edit_text("این بخش آمادهٔ اتصال سرویس‌دهنده است.",reply_markup=back())
    await q.answer()

@router.callback_query(F.data.startswith("buy:"))
async def buy(q:CallbackQuery,state):
    pid=int(q.data.split(":")[1])
    async with Session() as s: p=await s.get(Product,pid)
    if not p or not p.active: await q.answer("محصول موجود نیست",show_alert=True);return
    await state.update_data(product_id=pid);await state.set_state(Flow.recipient)
    await q.message.answer(f"{p.title} · قیمت واحد {p.price_minor:,}\nآیدی/مشخصات گیرنده یا عبارت «خودم» را بفرستید:")
    await q.answer()
@router.message(Flow.recipient)
async def recipient(message:Message,state):
    data=await state.get_data();recipient=message.text.strip()[:256]
    async with Session.begin() as s:
        user=await ensure_user(s,message.from_user.id,message.from_user.username)
        try: o=await create_order(s,user,data['product_id'],details={"recipient":recipient})
        except ShopError as e: await message.answer(str(e));await state.clear();return
    await state.clear()
    kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="پرداخت از کیف پول",callback_data=f"pay:{o.id}")],[InlineKeyboardButton(text="لغو",callback_data=f"cancel:{o.id}")]])
    await message.answer(f"سفارش {o.tracking_code} ثبت شد.\nمبلغ: {o.amount_minor:,}\nاین سفارش تا پرداخت، موجودی کالا را رزرو می‌کند.",reply_markup=kb)
    await notify_admins(message.bot,f"سفارش جدید {o.tracking_code} · منتظر پرداخت")
@router.callback_query(F.data.startswith("pay:"))
async def pay(q:CallbackQuery):
    oid=int(q.data.split(":")[1])
    try:
        async with Session.begin() as s:
            user=await ensure_user(s,q.from_user.id,q.from_user.username);o=await pay_wallet(s,user,oid)
    except ShopError as e: await q.answer(str(e),show_alert=True);return
    await q.message.edit_text(f"پرداخت انجام شد؛ کد پیگیری {o.tracking_code}.\nوضعیت: در صف پردازش دستی. پس از تحویل واقعی مدیر وضعیت را تکمیل می‌کند.")
    await notify_admins(q.bot,f"سفارش پرداخت‌شده برای پردازش دستی: {o.tracking_code} · {o.amount_minor:,}")
    await q.answer("پرداخت ثبت شد")
@router.callback_query(F.data.startswith("cancel:"))
async def cancel(q:CallbackQuery):
    oid=int(q.data.split(":")[1])
    try:
        async with Session.begin() as s:
            u=await ensure_user(s,q.from_user.id);o=await cancel_order(s,oid,"customer",u.id)
    except ShopError as e: await q.answer(str(e),show_alert=True);return
    await q.message.edit_text(f"سفارش لغو شد. وضعیت: {o.status}");await q.answer()
@router.callback_query(F.data.startswith("order:"))
async def order_details(q:CallbackQuery):
    oid=int(q.data.split(":")[1])
    async with Session() as s:
        u=await s.scalar(select(User).where(User.telegram_id==q.from_user.id));o=await s.scalar(select(Order).where(Order.id==oid,Order.user_id==u.id)) if u else None
    if not o: await q.answer("سفارش پیدا نشد",show_alert=True);return
    await q.message.answer(f"{o.tracking_code} · {o.status}\nمبلغ {o.amount_minor:,} · پرداخت {o.payment_status}\n{(o.details or {}).get('delivery_note','')}");await q.answer()
@router.callback_query(F.data=="transactions")
async def transactions(q:CallbackQuery):
    async with Session() as s:
        u=await s.scalar(select(User).where(User.telegram_id==q.from_user.id))
        rows=(await s.execute(select(LedgerEntry.amount_minor,LedgerTransaction.reference,LedgerTransaction.created_at).join(LedgerAccount,LedgerEntry.account_id==LedgerAccount.id).join(LedgerTransaction,LedgerEntry.transaction_id==LedgerTransaction.id).where(LedgerAccount.owner_type=="user",LedgerAccount.owner_id==str(u.id)).order_by(LedgerEntry.id.desc()).limit(15))).all() if u else []
    text="\n".join(f"{r.reference}: {r.amount_minor:+,} · {r.created_at:%Y-%m-%d}" for r in rows) or "گردشی ثبت نشده است."
    await q.message.answer("📋 گردش مالی اخیر\n"+text);await q.answer()

@router.message(Command("deposit"))
async def deposit_start(m:Message,state): await state.set_state(Flow.deposit);await m.answer("مبلغ به واحد خرد (حداقل ۱۰۰۰۰):")
@router.message(Flow.deposit)
async def deposit_create(m:Message,state):
    try: amount=int(m.text)
    except (ValueError,TypeError): await m.answer("عدد معتبر بفرستید.");return
    try:
        async with Session.begin() as s:
            u=await ensure_user(s,m.from_user.id,m.from_user.username);d=await request_deposit(s,u,amount)
    except ShopError as e: await m.answer(str(e));return
    await state.clear();await m.answer(f"درخواست واریز #{d.id} ثبت شد. پس از انتقال واقعی، شناسه رسید/مرجع را برای پشتیبانی بفرستید. رسید تصویری به‌تنهایی تأیید نیست.")
    await notify_admins(m.bot,f"درخواست واریز #{d.id} · {d.amount_minor:,} · کاربر {m.from_user.id} (بررسی وصول خارج از ربات الزامی است)")
@router.message(Command("withdraw"))
async def withdraw_start(m:Message,state): await state.set_state(Flow.withdraw_amount);await m.answer("مبلغ برداشت به واحد خرد (حداقل ۱۰۰۰۰):")
@router.message(Flow.withdraw_amount)
async def withdraw_amount(m:Message,state):
    try: amount=int(m.text)
    except (ValueError,TypeError): await m.answer("مبلغ عددی معتبر وارد کنید.");return
    await state.update_data(amount=amount);await state.set_state(Flow.withdraw_destination);await m.answer("مقصد پرداخت را وارد کنید. مدیر درخواست را بررسی می‌کند.")
@router.message(Flow.withdraw_destination)
async def withdraw_dest(m:Message,state):
    data=await state.get_data()
    try:
        async with Session.begin() as s:
            u=await ensure_user(s,m.from_user.id,m.from_user.username);w=await request_withdrawal(s,u,int(data['amount']),m.text)
    except (ShopError,ValueError) as e: await m.answer(str(e));return
    await state.clear();await m.answer(f"درخواست برداشت #{w.id} ثبت و مبلغ تا تصمیم مدیر مسدود شد.")
    await notify_admins(m.bot,f"درخواست برداشت #{w.id} · {w.amount_minor:,} · کاربر {m.from_user.id}")
@router.message(Command("ticket"))
async def ticket_start(m:Message,state): await state.set_state(Flow.ticket_subject);await m.answer("موضوع تیکت را وارد کنید:")
@router.message(Flow.ticket_subject)
async def ticket_subject(m:Message,state): await state.update_data(subject=m.text[:160]);await state.set_state(Flow.ticket_message);await m.answer("شرح درخواست را بفرستید:")
@router.message(Flow.ticket_message)
async def ticket_message(m:Message,state):
    data=await state.get_data()
    text=m.text or m.caption or ""
    file_id=m.photo[-1].file_id if m.photo else None
    async with Session.begin() as s:
        u=await ensure_user(s,m.from_user.id,m.from_user.username);from app.services.shop import add_ticket;t=await add_ticket(s,u,data['subject'],text,file_id)
    await state.clear();await m.answer(f"تیکت #{t.id} ثبت شد.")
    await notify_admins(m.bot,f"تیکت جدید #{t.id} از کاربر {m.from_user.id}")
@router.message(Command("cancel"))
async def cancel_flow(m:Message,state): await state.clear();await m.answer("عملیات لغو شد.",reply_markup=await menu_for_telegram_user(m.from_user.id))
@router.message()
async def fallback(m:Message): await m.answer("از منوی ربات استفاده کنید یا /cancel برای خروج از عملیات.",reply_markup=await menu_for_telegram_user(m.from_user.id))
