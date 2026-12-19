from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy import select, func
from app.core.config import settings
from app.db.base import Session
from app.db.models import (Admin, User, Product, Category, Order, DepositRequest, WithdrawalRequest,
                           Ticket, MenuButton, StoreSetting, ActivityLog, Payment)
from app.services.shop import cancel_order, approve_deposit, resolve_withdrawal, reply_ticket, ShopError
from app.services.ledger import balance
from datetime import datetime, timezone, timedelta

router=Router()
class AdminFlow(StatesGroup):
    product_create=State(); product_value=State(); deliver_note=State(); deposit_ref=State()
    withdraw_ref=State(); ticket_reply=State(); user_lookup=State(); admin_add=State()
    admin_remove=State(); menu_label=State(); menu_emoji=State(); menu_order=State(); setting_value=State()

ROLE_ACCESS={
    "operator":{"orders","users"},
    "catalog":{"products","menu"},
    "finance":{"deposits","withdrawals","reports","payments"},
    "support":{"tickets"},
}

def button(text,data,style=None,emoji_id=None):
    args={"text":text,"callback_data":data}
    if style: args["style"]=style
    if emoji_id: args["icon_custom_emoji_id"]=emoji_id
    return InlineKeyboardButton(**args)
def markup(rows): return InlineKeyboardMarkup(inline_keyboard=rows)
def admin_home(role):
    sections=[("orders","🧾 سفارش‌ها"),("products","🛍 محصولات"),("menu","🎨 ویرایش منو"),("users","👥 کاربران"),("deposits","➕ واریزها"),("withdrawals","📤 برداشت‌ها"),("tickets","🎫 پشتیبانی"),("reports","📊 گزارش مالی"),("payments","💳 پرداخت‌ها"),("settings","⚙️ تنظیمات فروشگاه"),("admins","🛡 مدیران"),("activity","📝 رویدادها")]
    visible=[(k,t) for k,t in sections if role=="owner" or k in ROLE_ACCESS.get(role,set())]
    rows=[[button("📌 داشبورد / تازه‌سازی","adm:home", "primary")]]
    pairs=[button(t,f"adm:{k}") for k,t in visible]
    rows.extend([pairs[i:i+2] for i in range(0,len(pairs),2)])
    return markup(rows)

async def dashboard_text():
    async with Session() as s:
        users=await s.scalar(select(func.count(User.id))) or 0
        orders=await s.scalar(select(func.count(Order.id))) or 0
        pending_orders=await s.scalar(select(func.count(Order.id)).where(Order.status.in_(["awaiting_payment","processing","awaiting_admin","delivering"]))) or 0
        pending_deposits=await s.scalar(select(func.count(DepositRequest.id)).where(DepositRequest.status=="pending")) or 0
        pending_withdrawals=await s.scalar(select(func.count(WithdrawalRequest.id)).where(WithdrawalRequest.status=="pending")) or 0
        open_tickets=await s.scalar(select(func.count(Ticket.id)).where(Ticket.status.in_(["open","answered"]))) or 0
    return ("🛠 پنل مدیریت فروشگاه\\n" f"👥 کاربران: {users}  ·  🧾 کل سفارش‌ها: {orders}\\n"
            f"⏳ سفارش‌های جاری: {pending_orders}  ·  💰 واریزهای منتظر: {pending_deposits}\\n"
            f"📤 برداشت‌های منتظر: {pending_withdrawals}  ·  🎫 تیکت‌های باز: {open_tickets}\\n\\n"
            "یک بخش را برای مدیریت انتخاب کنید:")

async def admin_role(tg_id:int)->str|None:
    if tg_id in settings.admins: return "owner"
    async with Session() as s:
        row=await s.scalar(select(Admin).where(Admin.telegram_id==tg_id,Admin.active.is_(True)))
        return row.role if row else None
async def permitted(tg_id:int,section:str)->bool:
    role=await admin_role(tg_id)
    return bool(role=="owner" or section in ROLE_ACCESS.get(role or "",set()))
async def log(s,actor,action,kind,obj,data=None):
    s.add(ActivityLog(actor=f"telegram-admin:{actor}",action=action,object_type=kind,object_id=str(obj),data=data or {}))

@router.message(Command("admin"))
async def admin_start(m:Message,state):
    await state.clear();role=await admin_role(m.from_user.id)
    if not role: await m.answer("⛔ دسترسی پنل مدیریت برای این شناسه فعال نیست.");return
    await m.answer(await dashboard_text(),reply_markup=admin_home(role))

@router.callback_query(F.data.startswith("adm:"))
async def admin_actions(q:CallbackQuery,state):
    role=await admin_role(q.from_user.id)
    if not role: await q.answer("دسترسی مجاز نیست",show_alert=True);return
    parts=q.data.split(":");action=parts[1]
    section=action if action in {"orders","products","menu","users","deposits","withdrawals","tickets","reports","payments","settings","admins","activity"} else None
    if action in {"order","deliver","order-cancel"}: section="orders"
    elif action.startswith("product-") or action=="product": section="products"
    elif action=="deposit": section="deposits"
    elif action.startswith("withdraw"): section="withdrawals"
    elif action.startswith("ticket"): section="tickets"
    elif action.startswith("user-"): section="users"
    elif action.startswith("menu-"): section="menu"
    elif action=="setting": section="settings"
    elif action.startswith("admin-"): section="admins"
    if section and not await permitted(q.from_user.id,section): await q.answer("این بخش برای نقش شما مجاز نیست",show_alert=True);return
    if action in {"home","cancel"}:
        await state.clear();await q.message.edit_text(await dashboard_text(),reply_markup=admin_home(role));await q.answer("داشبورد به‌روزرسانی شد");return
    if action=="orders":
        async with Session() as s: rows=(await s.scalars(select(Order).order_by(Order.id.desc()).limit(30))).all()
        kb=[[button(f"{o.tracking_code} · {o.status} · {o.amount_minor:,}",f"adm:order:{o.id}")] for o in rows]
        kb.append([button("⬅️ پنل","adm:home")]);await q.message.edit_text("سفارش‌های اخیر:",reply_markup=markup(kb));await q.answer();return
    if action=="order":
        oid=int(parts[2])
        async with Session() as s:o=await s.get(Order,oid)
        if not o: await q.answer("سفارش پیدا نشد",show_alert=True);return
        text=f"سفارش {o.tracking_code}\nوضعیت: {o.status} · پرداخت: {o.payment_status}\nمبلغ: {o.amount_minor:,}\nمحصول: {(o.details or {}).get('product_title','')}\nگیرنده: {(o.details or {}).get('recipient','')}"
        kb=[[button("✅ ثبت تحویل دستی","adm:deliver:"+str(oid),"success"),button("لغو / بازپرداخت","adm:order-cancel:"+str(oid),"danger")],[button("⬅️ سفارش‌ها","adm:orders")]]
        await q.message.edit_text(text,reply_markup=markup(kb));await q.answer();return
    if action=="deliver":
        oid=int(parts[2]);await state.update_data(order_id=oid);await state.set_state(AdminFlow.deliver_note)
        await q.message.answer("فقط پس از تحویل واقعی، کد/یادداشت تحویل را بفرستید. /admincancel برای لغو");await q.answer();return
    if action=="order-cancel":
        oid=int(parts[2])
        try:
            async with Session.begin() as s:o=await cancel_order(s,oid,f"telegram-admin:{q.from_user.id}")
        except ShopError as e: await q.answer(str(e),show_alert=True);return
        async with Session() as s:tg=await s.scalar(select(User.telegram_id).where(User.id==o.user_id))
        if settings.bot_token:
            try: await q.bot.send_message(tg,f"وضعیت سفارش {o.tracking_code}: {o.status}")
            except Exception: pass
        await q.answer(f"سفارش: {o.status}",show_alert=True);return
    if action=="products":
        async with Session() as s: rows=(await s.scalars(select(Product).order_by(Product.id.desc()).limit(50))).all()
        kb=[[button(f"{'🟢' if p.active else '⚪'} {p.title} · {p.price_minor:,} · موجودی {p.stock if p.stock is not None else '∞'}",f"adm:product:{p.id}")] for p in rows]
        kb.append([button("➕ محصول جدید","adm:product-add","success"),button("⬅️ پنل","adm:home")])
        await q.message.edit_text("مدیریت محصولات (قیمت‌ها به واحد خرد):",reply_markup=markup(kb));await q.answer();return
    if action=="product-add":
        async with Session() as s: cats=(await s.scalars(select(Category).where(Category.active.is_(True)).order_by(Category.sort_order))).all()
        await state.set_state(AdminFlow.product_create)
        await q.message.answer("اطلاعات محصول را در یک خط با | جدا کنید:\nsku | نام | کلیددسته | قیمت | موجودی یا - برای نامحدود | هزینه‌تمام‌شده یا -\nدسته‌ها: "+", ".join(c.key for c in cats)+"\nمثال: prem-3m | پریمیوم سه‌ماهه | premium | 500000 | 10 | 300000")
        await q.answer();return
    if action=="product":
        pid=int(parts[2])
        async with Session() as s:p=await s.get(Product,pid)
        if not p: await q.answer("محصول پیدا نشد",show_alert=True);return
        text=f"{p.title}\nSKU: {p.sku}\nقیمت: {p.price_minor:,}\nهزینه ثبت‌شده: {p.cost_minor if p.cost_minor is not None else 'نامشخص'}\nموجودی: {p.stock if p.stock is not None else 'نامحدود'}\nوضعیت: {'فعال' if p.active else 'غیرفعال'}"
        kb=[[button("💰 تغییر قیمت",f"adm:product-set:price:{pid}"),button("📦 تغییر موجودی",f"adm:product-set:stock:{pid}")],[button("🔄 فعال/غیرفعال",f"adm:product-toggle:{pid}")],[button("⬅️ محصولات","adm:products")]]
        await q.message.edit_text(text,reply_markup=markup(kb));await q.answer();return
    if action=="product-set":
        field=parts[2];pid=int(parts[3]);await state.update_data(field=field,product_id=pid);await state.set_state(AdminFlow.product_value)
        await q.message.answer("عدد جدید را وارد کنید. برای موجودی نامحدود، - وارد کنید.");await q.answer();return
    if action=="product-toggle":
        pid=int(parts[2])
        async with Session.begin() as s:
            p=await s.get(Product,pid)
            if not p: await q.answer("محصول پیدا نشد",show_alert=True);return
            p.active=not p.active;await log(s,q.from_user.id,"product.toggle","product",pid,{"active":p.active})
        await q.answer("وضعیت محصول ذخیره شد");return
    if action=="deposits":
        async with Session() as s: rows=(await s.scalars(select(DepositRequest).order_by(DepositRequest.id.desc()).limit(30))).all()
        kb=[[button(f"#{d.id} · کاربر {d.user_id} · {d.amount_minor:,} · {d.status}",f"adm:deposit:{d.id}")] for d in rows if d.status=="pending"]
        kb.append([button("⬅️ پنل","adm:home")]);await q.message.edit_text("واریزهای در انتظار بررسی بیرونی:",reply_markup=markup(kb));await q.answer();return
    if action=="deposit":
        did=int(parts[2]);await state.update_data(deposit_id=did);await state.set_state(AdminFlow.deposit_ref)
        await q.message.answer("فقط بعد از تأیید وصول واقعی، مرجع تسویه را وارد کنید:");await q.answer();return
    if action=="withdrawals":
        async with Session() as s: rows=(await s.scalars(select(WithdrawalRequest).order_by(WithdrawalRequest.id.desc()).limit(30))).all()
        kb=[[button(f"#{w.id} · کاربر {w.user_id} · {w.amount_minor:,} · {w.status}",f"adm:withdraw:{w.id}")] for w in rows if w.status=="pending"]
        kb.append([button("⬅️ پنل","adm:home")]);await q.message.edit_text("برداشت‌های در انتظار:",reply_markup=markup(kb));await q.answer();return
    if action=="withdraw":
        wid=int(parts[2])
        async with Session() as s:w=await s.get(WithdrawalRequest,wid)
        if not w: await q.answer("درخواست پیدا نشد",show_alert=True);return
        kb=[[button("✅ پرداخت شد (تسویه بیرونی)",f"adm:withdraw-approve:{wid}","success"),button("رد و آزادسازی",f"adm:withdraw-reject:{wid}","danger")],[button("⬅️ برداشت‌ها","adm:withdrawals")]]
        await q.message.edit_text(f"درخواست برداشت #{wid}\nکاربر: {w.user_id}\nمبلغ: {w.amount_minor:,} {w.currency}\nمقصد: {w.destination}\nوضعیت: {w.status}\nتأیید فقط پس از پرداخت واقعی.",reply_markup=markup(kb));await q.answer();return
    if action in {"withdraw-approve","withdraw-reject"}:
        wid=int(parts[2]);approve=action=="withdraw-approve"
        if approve:
            await state.update_data(withdrawal_id=wid);await state.set_state(AdminFlow.withdraw_ref)
            await q.message.answer("پس از تسویه واقعی، مرجع انتقال را وارد کنید:");await q.answer();return
        try:
            async with Session.begin() as s:w=await resolve_withdrawal(s,wid,False,f"telegram-admin:{q.from_user.id}")
        except ShopError as e: await q.answer(str(e),show_alert=True);return
        await notify_user(q,w.user_id,f"درخواست برداشت #{wid} رد شد و موجودی آزاد شد.")
        await q.answer("درخواست رد و موجودی آزاد شد",show_alert=True);return
    if action=="tickets":
        async with Session() as s: rows=(await s.scalars(select(Ticket).order_by(Ticket.id.desc()).limit(30))).all()
        kb=[[button(f"#{t.id} · {t.subject} · {t.status}",f"adm:ticket:{t.id}")] for t in rows if t.status!="closed"]
        kb.append([button("⬅️ پنل","adm:home")]);await q.message.edit_text("تیکت‌های باز:",reply_markup=markup(kb));await q.answer();return
    if action=="ticket":
        tid=int(parts[2])
        async with Session() as s:t=await s.get(Ticket,tid)
        if not t: await q.answer("تیکت پیدا نشد",show_alert=True);return
        body="\n".join(f"{m.get('by')}: {m.get('text','')} {'[تصویر موجود است]' if m.get('photo_file_id') else ''}" for m in (t.messages or []))
        await q.message.answer(f"تیکت #{tid} · {t.subject}\n{body}",reply_markup=markup([[button("✉️ پاسخ","adm:ticket-reply:"+str(tid),"primary"),button("⬅️ تیکت‌ها","adm:tickets")]]));await q.answer();return
    if action=="ticket-reply":
        tid=int(parts[2]);await state.update_data(ticket_id=tid);await state.set_state(AdminFlow.ticket_reply)
        await q.message.answer("پاسخ را بفرستید:");await q.answer();return
    if action=="users":
        await state.set_state(AdminFlow.user_lookup);await q.message.answer("شناسه عددی تلگرام یا username کاربر را وارد کنید:");await q.answer();return
    if action=="user-toggle":
        uid=int(parts[2])
        async with Session.begin() as s:
            u=await s.get(User,uid)
            if not u: await q.answer("کاربر پیدا نشد",show_alert=True);return
            u.blocked=not u.blocked;await log(s,q.from_user.id,"user.block_toggle","user",uid,{"blocked":u.blocked})
            blocked=u.blocked;tg=u.telegram_id
        await notify_user(q,tg,"دسترسی حساب شما مسدود شد." if blocked else "دسترسی حساب شما فعال شد.")
        await q.answer("ذخیره شد");return
    if action=="menu":
        async with Session() as s: rows=(await s.scalars(select(MenuButton).order_by(MenuButton.sort_order))).all()
        kb=[[button(f"{'✅' if b.active else '⛔'} {b.label} · {b.style}",f"adm:menu-item:{b.key}")] for b in rows]
        kb.append([button("⬅️ پنل","adm:home")]);await q.message.edit_text("ظاهر و رفتار دکمه‌های منوی اصلی:",reply_markup=markup(kb));await q.answer();return
    if action=="menu-item":
        key=parts[2]
        async with Session() as s:b=await s.scalar(select(MenuButton).where(MenuButton.key==key))
        if not b: await q.answer("دکمه پیدا نشد",show_alert=True);return
        kb=[[button("✏️ متن",f"adm:menu-label:{key}"),button("🎨 رنگ",f"adm:menu-style:{key}")],[button("✨ Premium Emoji ID",f"adm:menu-emoji:{key}")],[button("↕️ ترتیب",f"adm:menu-order:{key}"),button("↔️ تمام‌عرض/دوستونه",f"adm:menu-wide:{key}")],[button("فعال/غیرفعال",f"adm:menu-active:{key}")],[button("⬅️ منو","adm:menu")]]
        await q.message.edit_text(f"{b.label}\nرنگ: {b.style} · ترتیب: {b.sort_order} · {'فعال' if b.active else 'غیرفعال'} · {'تمام‌عرض' if b.wide else 'دوستونه'}\nآیکن فعلی: {b.icon_custom_emoji_id or 'ندارد'}",reply_markup=markup(kb));await q.answer();return
    if action in {"menu-label","menu-emoji","menu-order"}:
        key=parts[2];await state.update_data(menu_key=key,menu_action=action);await state.set_state({"menu-label":AdminFlow.menu_label,"menu-emoji":AdminFlow.menu_emoji,"menu-order":AdminFlow.menu_order}[action])
        prompts={"menu-label":"متن جدید دکمه را بفرستید:","menu-emoji":"شناسه عددی Custom Emoji را بفرستید؛ برای پاک‌کردن آیکن، - بفرستید:","menu-order":"عدد ترتیب را وارد کنید (۰ تا ۱۰۰۰):"}
        await q.message.answer(prompts[action]);await q.answer();return
    if action=="menu-style":
        key=parts[2]
        await q.message.answer("رنگ دکمه را انتخاب کنید:",reply_markup=markup([[button("آبی · primary",f"adm:menu-style-set:{key}:primary","primary"),button("سبز · success",f"adm:menu-style-set:{key}:success","success"),button("قرمز · danger",f"adm:menu-style-set:{key}:danger","danger")],[button("⬅️ برگشت",f"adm:menu-item:{key}")]]));await q.answer();return
    if action=="menu-style-set":
        key,style=parts[2],parts[3]
        if style not in {"primary","success","danger"}: await q.answer("رنگ نامعتبر",show_alert=True);return
        async with Session.begin() as s:
            b=await s.scalar(select(MenuButton).where(MenuButton.key==key))
            if not b: await q.answer("دکمه پیدا نشد",show_alert=True);return
            b.style=style;await log(s,q.from_user.id,"menu.style","menu_button",key,{"style":style})
        await q.answer("رنگ ذخیره شد");return
    if action in {"menu-wide","menu-active"}:
        key=parts[2]
        async with Session.begin() as s:
            b=await s.scalar(select(MenuButton).where(MenuButton.key==key))
            if not b: await q.answer("دکمه پیدا نشد",show_alert=True);return
            if action=="menu-wide": b.wide=not b.wide
            else: b.active=not b.active
            await log(s,q.from_user.id,"menu.layout_toggle","menu_button",key,{"wide":b.wide,"active":b.active})
        await q.answer("ذخیره شد؛ برای دیدن چیدمان جدید /start بزنید");return
    if action=="reports":
        async with Session() as s:
            total=await s.scalar(select(func.count(Order.id))) or 0
            paid=await s.scalar(select(func.coalesce(func.sum(Order.amount_minor),0)).where(Order.payment_status=="paid")) or 0
            pending=await s.scalar(select(func.count(Order.id)).where(Order.payment_status=="pending")) or 0
            users=await s.scalar(select(func.count(User.id))) or 0
            open_tickets=await s.scalar(select(func.count(Ticket.id)).where(Ticket.status.in_(["open","answered"]))) or 0
        await q.message.edit_text(f"📊 گزارش کلی\nکاربران: {users}\nکل سفارش‌ها: {total}\nسفارش‌های پرداخت‌شده فعلی: {paid:,} واحد خرد\nدر انتظار پرداخت: {pending}\nتیکت باز: {open_tickets}\nاین گزارش فروش ناخالص است؛ سود خالص بدون ثبت هزینه‌های کامل قابل اعلام نیست.",reply_markup=markup([[button("⬅️ پنل","adm:home")]]));await q.answer();return
    if action=="payments":
        async with Session() as s: rows=(await s.scalars(select(Payment).order_by(Payment.id.desc()).limit(20))).all()
        text="\n".join(f"#{p.id} {p.provider} · {p.status} · {p.amount_minor:,} · {p.provider_ref or ''}" for p in rows) or "پرداختی ثبت نشده است."
        await q.message.edit_text(text,reply_markup=markup([[button("⬅️ پنل","adm:home")]]));await q.answer();return
    if action=="settings":
        async with Session() as s: rows=(await s.scalars(select(StoreSetting).order_by(StoreSetting.key))).all()
        kb=[[button(f"{x.key} · {x.value[:25]}",f"adm:setting:{x.key}")] for x in rows]
        for key in ("shop_name","welcome_message","referral_bps","default_fee_bps","profit_bps","support_channel"):
            if key not in {x.key for x in rows}: kb.append([button(f"{key} · (تنظیم نشده)",f"adm:setting:{key}")])
        kb.append([button("⬅️ پنل","adm:home")]);await q.message.edit_text("تنظیمات مجاز فروشگاه (کلید و راز API در این بخش ذخیره نمی‌شود):",reply_markup=markup(kb));await q.answer();return
    if action=="setting":
        key=parts[2];await state.update_data(setting_key=key);await state.set_state(AdminFlow.setting_value)
        await q.message.answer(f"مقدار جدید برای {key} را بفرستید:");await q.answer();return
    if action=="admins":
        if role!="owner": await q.answer("فقط مالک می‌تواند مدیران را تغییر دهد",show_alert=True);return
        async with Session() as s: rows=(await s.scalars(select(Admin).order_by(Admin.id))).all()
        text="\n".join(f"{a.telegram_id} · {a.role} · {'فعال' if a.active else 'غیرفعال'}" for a in rows) or "مدیر دیتابیسی ثبت نشده است."
        kb=[[button("➕ افزودن مدیر","adm:admin-add","success"),button("➖ حذف/غیرفعال‌کردن","adm:admin-remove","danger")],[button("⬅️ پنل","adm:home")]]
        await q.message.edit_text("مدیران: "+text+"\nشناسه‌های ADMIN_IDS نقش مالک دارند.",reply_markup=markup(kb));await q.answer();return
    if action in {"admin-add","admin-remove"}:
        if role!="owner": await q.answer("فقط مالک",show_alert=True);return
        await state.set_state(AdminFlow.admin_add if action=="admin-add" else AdminFlow.admin_remove)
        await q.message.answer("برای افزودن: شناسه عددی,role (owner/operator/catalog/finance/support)\nبرای حذف، فقط شناسه عددی را بفرستید:");await q.answer();return
    if action=="activity":
        if role!="owner": await q.answer("فقط مالک",show_alert=True);return
        async with Session() as s: rows=(await s.scalars(select(ActivityLog).order_by(ActivityLog.id.desc()).limit(15))).all()
        text="\n".join(f"{a.actor} · {a.action} · {a.object_type}:{a.object_id}" for a in rows) or "رویدادی ثبت نشده است."
        await q.message.edit_text(text,reply_markup=markup([[button("⬅️ پنل","adm:home")]]));await q.answer();return
    await q.answer("عملیات ناشناخته است",show_alert=True)

async def notify_user(q:CallbackQuery,telegram_id:int,text:str):
    if not settings.bot_token:return
    try: await q.bot.send_message(telegram_id,text)
    except Exception: pass

@router.message(AdminFlow.deliver_note)
async def deliver_note(m:Message,state):
    if not await permitted(m.from_user.id,"orders"): await state.clear();return
    data=await state.get_data();note=(m.text or "").strip()[:1000]
    if not note: await m.answer("یادداشت خالی است؛ لغو یا متن واقعی تحویل را بفرستید.");return
    try:
        async with Session.begin() as s:
            o=await s.scalar(select(Order).where(Order.id==data["order_id"]).with_for_update())
            if not o or o.payment_status!="paid" or o.status not in {"processing","awaiting_admin","delivering"}: raise ShopError("سفارش پرداخت‌شده و آماده تحویل نیست")
            o.status="completed";o.details={**(o.details or {}),"delivery_note":note,"delivered_at":datetime.now(timezone.utc).isoformat()}
            tg=await s.scalar(select(User.telegram_id).where(User.id==o.user_id));tracking=o.tracking_code
            await log(s,m.from_user.id,"order.manual_delivery","order",o.id,{"note":note})
    except ShopError as e: await m.answer(str(e));await state.clear();return
    await state.clear();await m.answer(f"تحویل دستی سفارش {tracking} ثبت شد.")
    if settings.bot_token:
        try:await m.bot.send_message(tg,f"سفارش {tracking} تحویل شد. توضیحات: {note}")
        except Exception:pass

@router.message(AdminFlow.product_create)
async def create_product(m:Message,state):
    if not await permitted(m.from_user.id,"products"):await state.clear();return
    try:
        sku,title,cat_key,price,stock,cost=[x.strip() for x in m.text.split("|",5)]
        price=int(price);stock_value=None if stock in {"-",""} else int(stock);cost_value=None if cost in {"-",""} else int(cost)
        if price<=0 or (stock_value is not None and stock_value<0) or (cost_value is not None and cost_value<0): raise ValueError
        if len(sku)>80 or len(title)>160 or len(m.text)>2000: raise ValueError
        async with Session.begin() as s:
            category=await s.scalar(select(Category).where(Category.key==cat_key,Category.active.is_(True)))
            if not category: raise ShopError("کلید دسته‌بندی فعال پیدا نشد")
            if await s.scalar(select(Product.id).where(Product.sku==sku)): raise ShopError("SKU تکراری است")
            p=Product(category_id=category.id,sku=sku,title=title,price_minor=price,cost_minor=cost_value,stock=stock_value,active=True,fulfillment="manual")
            s.add(p);await s.flush();await log(s,m.from_user.id,"product.create","product",p.id,{"sku":sku})
    except (ValueError,AttributeError): await m.answer("قالب نامعتبر است. شش مقدار را با | جدا کنید؛ قیمت عدد مثبت، موجودی/هزینه عدد یا -.");return
    except ShopError as e: await m.answer(str(e));return
    await state.clear();await m.answer(f"محصول {title} ساخته شد؛ تا تعریف سرویس‌دهنده، پردازش آن دستی است.")

@router.message(AdminFlow.product_value)
async def update_product_value(m:Message,state):
    if not await permitted(m.from_user.id,"products"): await state.clear();return
    data=await state.get_data();raw=(m.text or "").strip()
    try:
        value=None if data["field"]=="stock" and raw=="-" else int(raw)
        if value is not None and (value<0 or value>10**12):raise ValueError
        if data["field"]=="price" and (value is None or value<=0):raise ValueError
        async with Session.begin() as s:
            p=await s.get(Product,data["product_id"])
            if not p:raise ShopError("محصول پیدا نشد")
            if data["field"]=="price":p.price_minor=value
            else:p.stock=value
            await log(s,m.from_user.id,"product.update","product",p.id,{data["field"]:value})
    except (ValueError,KeyError):await m.answer("عدد معتبر وارد کنید.");return
    except ShopError as e:await m.answer(str(e));await state.clear();return
    await state.clear();await m.answer("محصول به‌روزرسانی شد.")

@router.message(AdminFlow.deposit_ref)
async def deposit_reference(m:Message,state):
    if not await permitted(m.from_user.id,"deposits"):await state.clear();return
    data=await state.get_data()
    try:
        async with Session.begin() as s:d=await approve_deposit(s,data["deposit_id"],f"telegram-admin:{m.from_user.id}",(m.text or "").strip())
    except (ShopError,KeyError) as e:await m.answer(str(e));await state.clear();return
    await state.clear();await m.answer(f"درخواست واریز #{d.id} ثبت شد؛ فقط پس از راستی‌آزمایی واقعی وجه.")

@router.message(AdminFlow.withdraw_ref)
async def withdrawal_reference(m:Message,state):
    if not await permitted(m.from_user.id,"withdrawals"):await state.clear();return
    data=await state.get_data()
    try:
        async with Session.begin() as s:w=await resolve_withdrawal(s,data["withdrawal_id"],True,f"telegram-admin:{m.from_user.id}",(m.text or "").strip());tg=await s.scalar(select(User.telegram_id).where(User.id==w.user_id))
    except (ShopError,KeyError) as e:await m.answer(str(e));await state.clear();return
    await state.clear();await m.answer(f"برداشت #{w.id} تأیید شد؛ مرجع ثبت شد.")
    if settings.bot_token:
        try:await m.bot.send_message(tg,f"درخواست برداشت #{w.id} تسویه شد.")
        except Exception:pass

@router.message(AdminFlow.ticket_reply)
async def ticket_reply(m:Message,state):
    if not await permitted(m.from_user.id,"tickets"):await state.clear();return
    data=await state.get_data()
    try:
        async with Session.begin() as s:t=await reply_ticket(s,data["ticket_id"],f"admin:{m.from_user.id}",(m.text or "").strip());tg=await s.scalar(select(User.telegram_id).where(User.id==t.user_id))
    except (ShopError,KeyError) as e:await m.answer(str(e));await state.clear();return
    await state.clear();await m.answer(f"پاسخ تیکت #{t.id} ذخیره شد.")
    if settings.bot_token:
        try:await m.bot.send_message(tg,f"پاسخ پشتیبانی تیکت #{t.id}: {m.text}")
        except Exception:pass

@router.message(AdminFlow.user_lookup)
async def user_lookup(m:Message,state):
    if not await permitted(m.from_user.id,"users"):await state.clear();return
    raw=(m.text or "").strip().lstrip("@")
    async with Session() as s:
        u=await s.scalar(select(User).where(User.telegram_id==int(raw))) if raw.isdigit() else await s.scalar(select(User).where(User.username==raw))
        if not u:await m.answer("کاربر پیدا نشد.");await state.clear();return
        uid=u.id;tg=u.telegram_id;username=u.username;blocked=u.blocked;bal=await balance(s,"user",u.id,"IRT")
        order_count=await s.scalar(select(func.count(Order.id)).where(Order.user_id==u.id)) or 0
    await state.clear();await m.answer(f"کاربر #{uid}\nTelegram ID: {tg} · @{username or '-'}\nوضعیت: {'مسدود' if blocked else 'فعال'} · کیف پول: {bal:,} · سفارش: {order_count}",reply_markup=markup([[button("رفع مسدودی" if blocked else "مسدودسازی",f"adm:user-toggle:{uid}","success" if blocked else "danger"),button("⬅️ پنل","adm:home")]]))

@router.message(AdminFlow.admin_add)
async def admin_add(m:Message,state):
    if await admin_role(m.from_user.id)!="owner":await state.clear();return
    try:
        telegram_id_raw,role=[x.strip() for x in m.text.split(",",1)];telegram_id=int(telegram_id_raw)
        if telegram_id<=0 or role not in {"owner","operator","catalog","finance","support"}:raise ValueError
        async with Session.begin() as s:
            row=await s.scalar(select(Admin).where(Admin.telegram_id==telegram_id))
            if row:row.role=role;row.active=True
            else:s.add(Admin(telegram_id=telegram_id,role=role,active=True))
            await log(s,m.from_user.id,"admin.upsert","admin",telegram_id,{"role":role})
    except (ValueError,AttributeError):await m.answer("قالب: شناسه عددی,role؛ role یکی از owner/operator/catalog/finance/support.");return
    await state.clear();await m.answer("مدیر ثبت شد.")

@router.message(AdminFlow.admin_remove)
async def admin_remove(m:Message,state):
    if await admin_role(m.from_user.id)!="owner":await state.clear();return
    try:tg=int(m.text.strip())
    except (ValueError,AttributeError):await m.answer("شناسه عددی وارد کنید.");return
    if tg in settings.admins:await m.answer("مالک اصلی از ADMIN_IDS حذف نمی‌شود.");await state.clear();return
    async with Session.begin() as s:
        a=await s.scalar(select(Admin).where(Admin.telegram_id==tg))
        if a:a.active=False;await log(s,m.from_user.id,"admin.disable","admin",tg,{})
    await state.clear();await m.answer("دسترسی مدیر غیرفعال شد.")

@router.message(AdminFlow.menu_label)
async def menu_label(m:Message,state):
    if not await permitted(m.from_user.id,"menu"):await state.clear();return
    label=(m.text or "").strip()
    if not label or len(label)>80:await m.answer("متن باید بین ۱ تا ۸۰ نویسه باشد.");return
    data=await state.get_data()
    async with Session.begin() as s:
        b=await s.scalar(select(MenuButton).where(MenuButton.key==data["menu_key"]))
        if b:b.label=label;await log(s,m.from_user.id,"menu.label","menu_button",b.key,{"label":label})
    await state.clear();await m.answer("متن ذخیره شد. برای نمایش تازه /start بزنید.")

@router.message(AdminFlow.menu_emoji)
async def menu_emoji(m:Message,state):
    if not await permitted(m.from_user.id,"menu"):await state.clear();return
    raw=(m.text or "").strip();value=None if raw=="-" else raw
    if value is not None and (not value.isdigit() or len(value)>64):await m.answer("شناسه عددی Custom Emoji معتبر وارد کنید یا - برای پاک‌کردن.");return
    data=await state.get_data()
    async with Session.begin() as s:
        b=await s.scalar(select(MenuButton).where(MenuButton.key==data["menu_key"]))
        if b:b.icon_custom_emoji_id=value;await log(s,m.from_user.id,"menu.emoji","menu_button",b.key,{"set":bool(value)})
    await state.clear();await m.answer("آیکن ذخیره شد. برای نمایش تازه /start بزنید.")

@router.message(AdminFlow.menu_order)
async def menu_order(m:Message,state):
    if not await permitted(m.from_user.id,"menu"):await state.clear();return
    try:value=int(m.text)
    except (ValueError,TypeError):await m.answer("عدد ۰ تا ۱۰۰۰ وارد کنید.");return
    if not 0<=value<=1000:await m.answer("عدد ۰ تا ۱۰۰۰ وارد کنید.");return
    data=await state.get_data()
    async with Session.begin() as s:
        b=await s.scalar(select(MenuButton).where(MenuButton.key==data["menu_key"]))
        if b:b.sort_order=value;await log(s,m.from_user.id,"menu.order","menu_button",b.key,{"sort_order":value})
    await state.clear();await m.answer("ترتیب ذخیره شد. برای نمایش تازه /start بزنید.")

@router.message(AdminFlow.setting_value)
async def update_setting(m:Message,state):
    if await admin_role(m.from_user.id)!="owner":await state.clear();return
    data=await state.get_data();key=data["setting_key"];value=(m.text or "").strip()
    allowed={"shop_name","welcome_message","referral_bps","default_fee_bps","profit_bps","support_channel"}
    if key not in allowed or not value or len(value)>2000:await m.answer("مقدار نامعتبر است.");return
    if key.endswith("_bps") and (not value.isdigit() or int(value)>10000):await m.answer("عدد basis points باید بین ۰ تا ۱۰۰۰۰ باشد.");return
    async with Session.begin() as s:
        row=await s.get(StoreSetting,key)
        if row:row.value=value
        else:s.add(StoreSetting(key=key,value=value))
        await log(s,m.from_user.id,"setting.update","setting",key,{"value":value})
    await state.clear();await m.answer("تنظیم ذخیره شد؛ برای متن خوشامدگویی جدید از /start استفاده کنید.")
