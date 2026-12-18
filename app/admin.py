import hmac, time
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from aiogram import Bot
import logging
from pydantic import BaseModel, Field
from typing import Literal
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.db.base import Session
from app.db.models import User, Product, Category, Order, DepositRequest, Ticket, ActivityLog, LedgerEntry, LedgerAccount, LedgerTransaction, WithdrawalRequest, Admin, StoreSetting, ReferralReward, Payment, MenuButton
from app.services.shop import cancel_order, approve_deposit, reply_ticket, resolve_withdrawal
from app.services.ledger import post

router=APIRouter()
async def notify_user(telegram_id:int,text:str):
    if not settings.bot_token: return
    bot=Bot(settings.bot_token)
    try: await bot.send_message(telegram_id,text)
    except Exception: logging.getLogger(__name__).exception("Telegram notification failed")
    finally: await bot.session.close()
async def db():
    async with Session() as s: yield s
_requests:dict[str,list[float]]={}
async def admin_auth(request:Request,authorization:str|None=Header(default=None)):
    # Lightweight per-process guard; place behind a trusted reverse proxy. Redis-backed limiting can replace it in multi-worker deployments.
    now=time.monotonic(); forwarded=request.headers.get("x-forwarded-for","").split(",",1)[0].strip(); ip=forwarded or (request.client.host if request.client else "unknown")
    hits=[t for t in _requests.get(ip,[]) if now-t<60]
    if len(hits)>=120: raise HTTPException(429,"Rate limit exceeded")
    hits.append(now);_requests[ip]=hits
    if len(_requests)>5000:
        for k,v in list(_requests.items()):
            if not v or now-v[-1]>=60: _requests.pop(k,None)
    token=(authorization or "").removeprefix("Bearer ")
    if not settings.admin_web_token: raise HTTPException(503,"Admin web token is not configured")
    if not hmac.compare_digest(token,settings.admin_web_token): raise HTTPException(401,"Unauthorized")
    return "web-admin"
class ProductIn(BaseModel):
    category_id:int; sku:str=Field(min_length=2,max_length=80); title:str=Field(min_length=1,max_length=160)
    description:str=""; price_minor:int=Field(gt=0,le=10**12); cost_minor:int|None=Field(default=None,ge=0,le=10**12); stock:int|None=Field(default=None,ge=0); active:bool=True
    min_qty:int=Field(default=1,ge=1,le=1_000_000); max_qty:int|None=Field(default=None,ge=1,le=1_000_000)
class ProductPatch(BaseModel):
    price_minor:int|None=Field(default=None,gt=0,le=10**12)
    cost_minor:int|None=Field(default=None,ge=0,le=10**12)
    stock:int|None=Field(default=None,ge=0)
    active:bool|None=None
class CategoryIn(BaseModel):
    key:str=Field(min_length=2,max_length=64); title:str=Field(min_length=1,max_length=120); sort_order:int=0; active:bool=True
class TicketReply(BaseModel): message:str=Field(min_length=1,max_length=4000)
class DepositApprove(BaseModel): provider_reference:str=Field(min_length=3,max_length=120)
class StatusIn(BaseModel): note:str=Field(min_length=1,max_length=1000)

@router.get("/admin",response_class=HTMLResponse)
async def dashboard(): return HTMLResponse(PAGE)
@router.get("/api/admin/summary",dependencies=[Depends(admin_auth)])
async def summary(s:AsyncSession=Depends(db)):
    users=await s.scalar(select(func.count(User.id))) or 0
    orders=await s.scalar(select(func.count(Order.id))) or 0
    pending=await s.scalar(select(func.count(Order.id)).where(Order.status.in_(["awaiting_payment","processing","awaiting_admin","delivering"]))) or 0
    sales=await s.scalar(select(func.coalesce(func.sum(Order.amount_minor),0)).where(Order.payment_status=="paid")) or 0
    tickets=await s.scalar(select(func.count(Ticket.id)).where(Ticket.status.in_(["open","answered"]))) or 0
    return {"users":users,"orders":orders,"pending_orders":pending,"paid_sales_minor":int(sales),"open_tickets":tickets}
@router.get("/api/admin/products",dependencies=[Depends(admin_auth)])
async def products(s:AsyncSession=Depends(db)):
    return [{"id":p.id,"category_id":p.category_id,"sku":p.sku,"title":p.title,"description":p.description,"price_minor":p.price_minor,"cost_minor":p.cost_minor,"stock":p.stock,"active":p.active,"min_qty":p.min_qty,"max_qty":p.max_qty} for p in (await s.scalars(select(Product).order_by(Product.id.desc()))).all()]
@router.post("/api/admin/products",dependencies=[Depends(admin_auth)])
async def add_product(data:ProductIn,s:AsyncSession=Depends(db)):
    if not await s.get(Category,data.category_id): raise HTTPException(404,"Category not found")
    if await s.scalar(select(Product.id).where(Product.sku==data.sku)): raise HTTPException(409,"SKU exists")
    p=Product(**data.model_dump());s.add(p);await s.flush();s.add(ActivityLog(actor="web-admin",action="product.create",object_type="product",object_id=str(p.id),data={"sku":p.sku}));await s.commit();return {"id":p.id}
@router.patch("/api/admin/products/{pid}",dependencies=[Depends(admin_auth)])
async def edit_product(pid:int,data:ProductIn,s:AsyncSession=Depends(db)):
    p=await s.get(Product,pid)
    if not p: raise HTTPException(404,"Product not found")
    if data.sku!=p.sku and await s.scalar(select(Product.id).where(Product.sku==data.sku)): raise HTTPException(409,"SKU exists")
    for k,v in data.model_dump().items(): setattr(p,k,v)
    s.add(ActivityLog(actor="web-admin",action="product.update",object_type="product",object_id=str(pid),data={"sku":p.sku,"price_minor":p.price_minor,"stock":p.stock}))
    await s.commit();return {"ok":True}
@router.patch("/api/admin/products/{pid}/inventory",dependencies=[Depends(admin_auth)])
async def patch_product(pid:int,data:ProductPatch,s:AsyncSession=Depends(db)):
    p=await s.get(Product,pid)
    if not p: raise HTTPException(404,"Product not found")
    changes=data.model_dump(exclude_unset=True)
    if not changes: raise HTTPException(400,"No changes provided")
    for k,v in changes.items(): setattr(p,k,v)
    s.add(ActivityLog(actor="web-admin",action="product.price_inventory",object_type="product",object_id=str(pid),data=changes))
    await s.commit();return {"ok":True}
@router.get("/api/admin/categories",dependencies=[Depends(admin_auth)])
async def categories(s:AsyncSession=Depends(db)):
    return [{"id":c.id,"key":c.key,"title":c.title,"sort_order":c.sort_order,"active":c.active} for c in (await s.scalars(select(Category).order_by(Category.sort_order))).all()]
@router.post("/api/admin/categories",dependencies=[Depends(admin_auth)])
async def add_category(data:CategoryIn,s:AsyncSession=Depends(db)):
    if await s.scalar(select(Category.id).where(Category.key==data.key)): raise HTTPException(409,"Key exists")
    c=Category(**data.model_dump());s.add(c);await s.flush();s.add(ActivityLog(actor="web-admin",action="category.create",object_type="category",object_id=str(c.id),data={"key":c.key}));await s.commit();return {"id":c.id}
@router.patch("/api/admin/categories/{cid}",dependencies=[Depends(admin_auth)])
async def edit_category(cid:int,data:CategoryIn,s:AsyncSession=Depends(db)):
    c=await s.get(Category,cid)
    if not c: raise HTTPException(404,"Category not found")
    if data.key!=c.key and await s.scalar(select(Category.id).where(Category.key==data.key)): raise HTTPException(409,"Key exists")
    for k,v in data.model_dump().items(): setattr(c,k,v)
    s.add(ActivityLog(actor="web-admin",action="category.update",object_type="category",object_id=str(cid),data={"key":data.key}))
    await s.commit();return {"ok":True}
@router.get("/api/admin/orders",dependencies=[Depends(admin_auth)])
async def orders(s:AsyncSession=Depends(db)):
    return [{"id":o.id,"tracking_code":o.tracking_code,"user_id":o.user_id,"amount_minor":o.amount_minor,"currency":o.currency,"payment_status":o.payment_status,"status":o.status,"details":o.details,"created_at":o.created_at.isoformat()} for o in (await s.scalars(select(Order).order_by(Order.id.desc()).limit(200))).all()]
@router.post("/api/admin/orders/{oid}/deliver",dependencies=[Depends(admin_auth)])
async def deliver(oid:int,data:StatusIn,s:AsyncSession=Depends(db)):
    async with Session.begin() as s:
        o=await s.scalar(select(Order).where(Order.id==oid).with_for_update())
        if not o: raise HTTPException(404,"Order not found")
        if o.payment_status!="paid" or o.status not in {"processing","awaiting_admin","delivering"}: raise HTTPException(409,"Order is not eligible for manual fulfillment")
        o.status="completed"; o.details={**(o.details or {}),"delivery_note":data.note,"delivered_at":datetime.now(timezone.utc).isoformat()}
        tg=await s.scalar(select(User.telegram_id).where(User.id==o.user_id)); tracking=o.tracking_code
        s.add(ActivityLog(actor="web-admin",action="order.manual_delivery",object_type="order",object_id=str(oid),data={"note":data.note}))
    await notify_user(tg,f"سفارش {tracking} تحویل شد. توضیحات: {data.note}")
    return {"ok":True}
@router.post("/api/admin/orders/{oid}/cancel",dependencies=[Depends(admin_auth)])
async def cancel(oid:int,s:AsyncSession=Depends(db)):
    try:
        async with Session.begin() as s: await cancel_order(s,oid,"web-admin")
    except ValueError as e: raise HTTPException(409,str(e))
    return {"ok":True}
@router.get("/api/admin/reports/aggregate",dependencies=[Depends(admin_auth)])
async def aggregate_reports(period:str="weekly",days:int=90,s:AsyncSession=Depends(db)):
    if period not in {"daily","weekly","monthly"} or days<1 or days>365: raise HTTPException(400,"Invalid period or days")
    since=datetime.now(timezone.utc)-timedelta(days=days)
    orders=(await s.scalars(select(Order).where(Order.created_at>=since).order_by(Order.created_at))).all()
    groups={}
    for o in orders:
        dt=o.created_at
        if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
        key=dt.date().isoformat() if period=="daily" else (f"{dt.isocalendar().year}-W{dt.isocalendar().week:02d}" if period=="weekly" else dt.strftime("%Y-%m"))
        g=groups.setdefault(key,{"period":key,"paid_revenue_minor":0,"paid_orders":0,"recorded_cost_minor":0,"paid_orders_missing_cost":0,"recorded_gross_margin_minor":0})
        if o.payment_status=="paid":
            g["paid_revenue_minor"]+=o.amount_minor;g["paid_orders"]+=1
            if o.cost_minor is None:g["paid_orders_missing_cost"]+=1
            else:g["recorded_cost_minor"]+=o.cost_minor
    for g in groups.values():
        g["recorded_gross_margin_minor"]=None if g["paid_orders_missing_cost"] else g["paid_revenue_minor"]-g["recorded_cost_minor"]
    return {"period_type":period,"note":"Gross margin uses only recorded product costs; excludes fees, referral rewards, tax and overhead. Null indicates missing product cost.","rows":list(groups.values())}
@router.get("/api/admin/payments",dependencies=[Depends(admin_auth)])
async def payments(s:AsyncSession=Depends(db)):
    return [{"id":p.id,"provider":p.provider,"provider_ref":p.provider_ref,"order_id":p.order_id,"amount_minor":p.amount_minor,"status":p.status,"created_at":p.created_at.isoformat()} for p in (await s.scalars(select(Payment).order_by(Payment.id.desc()).limit(200))).all()]
@router.get("/api/admin/deposits",dependencies=[Depends(admin_auth)])
async def deposits(s:AsyncSession=Depends(db)):
    return [{"id":d.id,"user_id":d.user_id,"amount_minor":d.amount_minor,"status":d.status,"created_at":d.created_at.isoformat()} for d in (await s.scalars(select(DepositRequest).order_by(DepositRequest.id.desc()).limit(100))).all()]
@router.post("/api/admin/deposits/{did}/approve",dependencies=[Depends(admin_auth)])
async def deposit_approve(did:int,data:DepositApprove,s:AsyncSession=Depends(db)):
    try:
        async with Session.begin() as s: await approve_deposit(s,did,"web-admin",data.provider_reference)
    except ValueError as e: raise HTTPException(409,str(e))
    return {"ok":True,"warning":"Confirm funds independently before approval."}
@router.get("/api/admin/tickets",dependencies=[Depends(admin_auth)])
async def tickets(s:AsyncSession=Depends(db)):
    return [{"id":t.id,"user_id":t.user_id,"subject":t.subject,"status":t.status,"messages":t.messages} for t in (await s.scalars(select(Ticket).order_by(Ticket.id.desc()).limit(100))).all()]
@router.post("/api/admin/tickets/{tid}/reply",dependencies=[Depends(admin_auth)])
async def ticket_reply(tid:int,data:TicketReply,s:AsyncSession=Depends(db)):
    try:
        async with Session.begin() as s:
            t=await reply_ticket(s,tid,"admin",data.message);tg=await s.scalar(select(User.telegram_id).where(User.id==t.user_id))
    except ValueError as e: raise HTTPException(409,str(e))
    await notify_user(tg,f"پاسخ پشتیبانی تیکت #{tid}: {data.message}")
    return {"ok":True}
@router.get("/api/admin/reports",dependencies=[Depends(admin_auth)])
async def reports(s:AsyncSession=Depends(db)):
    now=datetime.now(timezone.utc); start=now-timedelta(days=30)
    result=[]
    for n in range(29,-1,-1):
        day=(now-timedelta(days=n)).date(); lo=datetime.combine(day,datetime.min.time(),tzinfo=timezone.utc); hi=lo+timedelta(days=1)
        gross=await s.scalar(select(func.coalesce(func.sum(Order.amount_minor),0)).where(Order.payment_status=="paid",Order.created_at>=lo,Order.created_at<hi)) or 0
        count=await s.scalar(select(func.count(Order.id)).where(Order.created_at>=lo,Order.created_at<hi)) or 0
        cost=await s.scalar(select(func.sum(Order.cost_minor)).where(Order.payment_status=="paid",Order.created_at>=lo,Order.created_at<hi))
        unknown=await s.scalar(select(func.count(Order.id)).where(Order.payment_status=="paid",Order.cost_minor.is_(None),Order.created_at>=lo,Order.created_at<hi)) or 0
        result.append({"date":day.isoformat(),"revenue_minor":int(gross),"cost_minor":int(cost or 0),"estimated_gross_profit_minor":None if unknown else int(gross)-int(cost or 0),"paid_orders_missing_cost":int(unknown),"orders":int(count)})
    return result

class WithdrawalResolve(BaseModel): approve:bool; settlement_reference:str=""
class AdminCreate(BaseModel): telegram_id:int; role:str=Field(pattern="^(owner|finance|support|catalog)$")
class UserBlock(BaseModel): blocked:bool
class SettingIn(BaseModel): value:str=Field(max_length=2000)
class MenuButtonPatch(BaseModel):
    label:str|None=Field(default=None,min_length=1,max_length=80)
    style:Literal["primary","success","danger"]|None=None
    icon_custom_emoji_id:str|None=Field(default=None,pattern=r"^[0-9]{1,64}$")
    sort_order:int|None=Field(default=None,ge=0,le=1000)
    active:bool|None=None
    wide:bool|None=None
class Adjustment(BaseModel): amount_minor:int=Field(gt=0,le=10**12); reason:str=Field(min_length=5,max_length=500)

@router.get("/api/admin/users",dependencies=[Depends(admin_auth)])
async def users(q:str="",s:AsyncSession=Depends(db)):
    stmt=select(User).order_by(User.id.desc()).limit(200)
    if q.isdigit(): stmt=stmt.where((User.telegram_id==int(q)) | (User.id==int(q)))
    elif q: stmt=stmt.where(User.username.ilike(f"%{q[:64]}%"))
    rows=(await s.scalars(stmt)).all()
    return [{"id":u.id,"telegram_id":u.telegram_id,"username":u.username,"blocked":u.blocked,"referrer_id":u.referrer_id,"created_at":u.created_at.isoformat()} for u in rows]
@router.post("/api/admin/users/{uid}/block",dependencies=[Depends(admin_auth)])
async def block_user(uid:int,data:UserBlock,s:AsyncSession=Depends(db)):
    u=await s.get(User,uid)
    if not u: raise HTTPException(404,"User not found")
    u.blocked=data.blocked;s.add(ActivityLog(actor="web-admin",action="user.block" if data.blocked else "user.unblock",object_type="user",object_id=str(uid),data={}))
    await s.commit();return {"ok":True}
@router.get("/api/admin/users/{uid}/ledger",dependencies=[Depends(admin_auth)])
async def user_ledger(uid:int,s:AsyncSession=Depends(db)):
    if not await s.get(User,uid): raise HTTPException(404,"User not found")
    rows=(await s.execute(select(LedgerEntry.amount_minor,LedgerAccount.currency,LedgerTransaction.reference,LedgerTransaction.created_at).join(LedgerAccount,LedgerEntry.account_id==LedgerAccount.id).join(LedgerTransaction,LedgerEntry.transaction_id==LedgerTransaction.id).where(LedgerAccount.owner_type=="user",LedgerAccount.owner_id==str(uid)).order_by(LedgerEntry.id.desc()).limit(100))).all()
    return [{"amount_minor":x.amount_minor,"currency":x.currency,"reference":x.reference,"created_at":x.created_at.isoformat()} for x in rows]
@router.post("/api/admin/users/{uid}/adjust",dependencies=[Depends(admin_auth)])
async def adjust_wallet(uid:int,data:Adjustment,s:AsyncSession=Depends(db)):
    if not await s.get(User,uid): raise HTTPException(404,"User not found")
    try:
        async with Session.begin() as s:
            ref="adjust:"+__import__('uuid').uuid4().hex
            await post(s,idempotency_key=ref,reference=data.reason,currency="IRT",postings=[("user",str(uid),data.amount_minor),("system","manual-adjustment",-data.amount_minor)])
            s.add(ActivityLog(actor="web-admin",action="wallet.adjust",object_type="user",object_id=str(uid),data={"amount":data.amount_minor,"reason":data.reason}))
    except ValueError as e: raise HTTPException(409,str(e))
    return {"ok":True}
@router.get("/api/admin/withdrawals",dependencies=[Depends(admin_auth)])
async def withdrawals(s:AsyncSession=Depends(db)):
    return [{"id":w.id,"user_id":w.user_id,"amount_minor":w.amount_minor,"destination":w.destination,"currency":w.currency,"status":w.status,"created_at":w.created_at.isoformat()} for w in (await s.scalars(select(WithdrawalRequest).order_by(WithdrawalRequest.id.desc()).limit(200))).all()]
@router.post("/api/admin/withdrawals/{wid}/resolve",dependencies=[Depends(admin_auth)])
async def withdrawal_resolve(wid:int,data:WithdrawalResolve,s:AsyncSession=Depends(db)):
    try:
        async with Session.begin() as s:
            w=await resolve_withdrawal(s,wid,data.approve,"web-admin",data.settlement_reference)
            tg=await s.scalar(select(User.telegram_id).where(User.id==w.user_id));status=w.status
    except ValueError as e: raise HTTPException(409,str(e))
    await notify_user(tg,f"درخواست برداشت #{wid} به وضعیت {status} تغییر کرد.")
    return {"ok":True,"warning":"For approval, pay the destination externally and retain the settlement reference."}
@router.get("/api/admin/admins",dependencies=[Depends(admin_auth)])
async def list_admins(s:AsyncSession=Depends(db)):
    return [{"telegram_id":a.telegram_id,"role":a.role,"active":a.active} for a in (await s.scalars(select(Admin).order_by(Admin.id))).all()]
@router.post("/api/admin/admins",dependencies=[Depends(admin_auth)])
async def create_admin(data:AdminCreate,s:AsyncSession=Depends(db)):
    a=await s.scalar(select(Admin).where(Admin.telegram_id==data.telegram_id))
    if a: a.role=data.role;a.active=True
    else: s.add(Admin(telegram_id=data.telegram_id,role=data.role,active=True))
    s.add(ActivityLog(actor="web-admin",action="admin.upsert",object_type="admin",object_id=str(data.telegram_id),data={"role":data.role}));await s.commit();return {"ok":True}
@router.get("/api/admin/menu",dependencies=[Depends(admin_auth)])
async def get_menu(s:AsyncSession=Depends(db)):
    return [{"key":b.key,"label":b.label,"style":b.style,"icon_custom_emoji_id":b.icon_custom_emoji_id,"sort_order":b.sort_order,"active":b.active,"wide":b.wide} for b in (await s.scalars(select(MenuButton).order_by(MenuButton.sort_order,MenuButton.id))).all()]
@router.patch("/api/admin/menu/{key}",dependencies=[Depends(admin_auth)])
async def update_menu_button(key:str,data:MenuButtonPatch,s:AsyncSession=Depends(db)):
    b=await s.scalar(select(MenuButton).where(MenuButton.key==key))
    if not b: raise HTTPException(404,"Menu item not found")
    changes=data.model_dump(exclude_unset=True)
    if not changes: raise HTTPException(400,"No changes provided")
    for field,value in changes.items(): setattr(b,field,value)
    s.add(ActivityLog(actor="web-admin",action="menu.button.update",object_type="menu_button",object_id=key,data=changes))
    await s.commit();return {"ok":True}
@router.get("/api/admin/settings",dependencies=[Depends(admin_auth)])
async def settings_list(s:AsyncSession=Depends(db)):
    safe={"shop_name","welcome_message","support_channel","referral_bps","default_fee_bps","profit_bps"}
    rows=(await s.scalars(select(StoreSetting).where(StoreSetting.key.in_(safe)))).all()
    return {x.key:x.value for x in rows}
@router.put("/api/admin/settings/{key}",dependencies=[Depends(admin_auth)])
async def settings_set(key:str,data:SettingIn,s:AsyncSession=Depends(db)):
    allowed={"shop_name","welcome_message","support_channel","referral_bps","default_fee_bps","profit_bps"}
    if key not in allowed: raise HTTPException(400,"Setting not allowed; secrets must stay in environment/secret store")
    if key.endswith("_bps") and (not data.value.isdigit() or int(data.value)>10000): raise HTTPException(400,"basis points out of range")
    row=await s.get(StoreSetting,key)
    if row: row.value=data.value
    else: s.add(StoreSetting(key=key,value=data.value))
    s.add(ActivityLog(actor="web-admin",action="setting.update",object_type="setting",object_id=key,data={"value":data.value}));await s.commit();return {"ok":True}
@router.get("/api/admin/activity",dependencies=[Depends(admin_auth)])
async def activities(s:AsyncSession=Depends(db)):
    return [{"actor":a.actor,"action":a.action,"object_type":a.object_type,"object_id":a.object_id,"data":a.data,"created_at":a.created_at.isoformat()} for a in (await s.scalars(select(ActivityLog).order_by(ActivityLog.id.desc()).limit(200))).all()]
@router.get("/api/admin/referrals",dependencies=[Depends(admin_auth)])
async def referrals(s:AsyncSession=Depends(db)):
    return [{"referrer_id":r.referrer_id,"referred_id":r.referred_id,"amount_minor":r.amount_minor,"status":r.status} for r in (await s.scalars(select(ReferralReward).order_by(ReferralReward.id.desc()).limit(200))).all()]

PAGE='''<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>مدیریت VPNSTOR</title><style>*{box-sizing:border-box}body{margin:0;background:#f2f5fa;color:#182338;font:15px system-ui}header{background:#14233d;color:white;padding:22px 5vw;display:flex;justify-content:space-between;align-items:center}main{max-width:1100px;margin:28px auto;padding:0 18px}.card{background:white;border:1px solid #e3e9f2;border-radius:16px;padding:20px;box-shadow:0 8px 24px #10203b0a}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px}.metric{font-size:28px;font-weight:700;color:#315fe9;margin-top:8px}.row{display:flex;gap:10px;flex-wrap:wrap;margin:16px 0}input,button{border:1px solid #d8e0eb;border-radius:10px;padding:11px;font:inherit}button{background:#315fe9;color:white;border:0;cursor:pointer}button.secondary{background:#eaf0ff;color:#274ec2}table{border-collapse:collapse;width:100%;margin-top:12px}td,th{text-align:right;padding:10px;border-bottom:1px solid #eef1f5}.muted{color:#68778d}pre{white-space:pre-wrap}section{margin-top:18px}.hidden{display:none}@media(max-width:600px){table{font-size:12px}}</style><header><strong>VPNSTOR · پنل مدیریت</strong><span>مدیریت امن فروشگاه</span></header><main><div class="card"><label>توکن پنل مدیر <input id="token" type="password" placeholder="ADMIN_WEB_TOKEN" autocomplete="current-password"></label><button onclick="loadAll()">ورود / بروزرسانی</button><p class="muted">توکن فقط در حافظه همین صفحه استفاده می‌شود.</p></div><section id="stats" class="grid"></section><div class="row"><button class="secondary" onclick="show('orders')">سفارش‌ها</button><button class="secondary" onclick="show('products')">محصولات</button><button class="secondary" onclick="show('categories')">دسته‌ها</button><button class="secondary" onclick="show('tickets')">تیکت‌ها</button><button class="secondary" onclick="show('deposits')">درخواست‌های واریز</button><button class="secondary" onclick="show('payments')">پرداخت‌ها</button><button class="secondary" onclick="show('reports')">گزارش ۳۰ روز</button><button class="secondary" onclick="show('users')">کاربران</button><button class="secondary" onclick="show('withdrawals')">برداشت‌ها</button><button class="secondary" onclick="show('admins')">مدیران</button><button class="secondary" onclick="show('activity')">گزارش فعالیت</button><button class="secondary" onclick="show('referrals')">زیرمجموعه‌ها</button><button class="secondary" onclick="show('settings')">تنظیمات</button><button class="secondary" onclick="show('menu')">ظاهر منو</button></div><section id="panel" class="card"><h2>خلاصه</h2><p>برای مدیریت، توکن را وارد کنید.</p></section></main><script>let data={};async function api(path,opts={}){let r=await fetch('/api/admin/'+path,{...opts,headers:{'Content-Type':'application/json','Authorization':'Bearer '+document.querySelector('#token').value,...(opts.headers||{})}});let d=await r.json();if(!r.ok)throw Error(d.detail||r.status);return d}async function loadAll(){try{let x=await api('summary');document.querySelector('#stats').innerHTML=Object.entries({'کاربران':x.users,'کل سفارش‌ها':x.orders,'در انتظار رسیدگی':x.pending_orders,'فروش ثبت‌شده (واحد خرد)':x.paid_sales_minor,'تیکت‌های باز':x.open_tickets}).map(([a,b])=>`<div class="card">${a}<div class="metric">${b}</div></div>`).join('');show('orders')}catch(e){alert(e.message)}}function esc(x){return String(x??'').replace(/[&<>\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',"'":'&#39;'}[c]))}function table(rows){if(!rows.length)return '<p>موردی وجود ندارد.</p>';let keys=Object.keys(rows[0]);return '<div style=\"overflow:auto\"><table><thead><tr>'+keys.map(k=>`<th>${esc(k)}</th>`).join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+keys.map(k=>`<td>${esc(typeof r[k]==='object'?JSON.stringify(r[k]):r[k])}</td>`).join('')+'</tr>').join('')+'</tbody></table></div>'}async function show(name){try{let rows=await api(name);if(name==='settings')rows=Object.entries(rows).map(([key,value])=>({key,value}));data[name]=rows;let html='<h2>'+({orders:'سفارش‌ها',products:'محصولات',tickets:'تیکت‌ها',deposits:'درخواست‌های واریز',payments:'پرداخت‌ها',reports:'گزارش فروش',categories:'دسته‌بندی‌ها',users:'مدیریت کاربران',withdrawals:'برداشت‌ها',admins:'مدیران و نقش‌ها',activity:'گزارش فعالیت',referrals:'زیرمجموعه‌ها',settings:'تنظیمات',menu:'دکمه‌های منوی ربات'}[name])+'</h2>';if(name==='menu')html+=`<p class="muted">رنگ دکمه‌های inline در Telegram: آبی، سبز یا قرمز. برای آیکن Premium Emoji، شناسهٔ عددی Custom Emoji را وارد کنید؛ متن دکمه نیز قابل تغییر است.</p><form class="row" onsubmit="saveMenu(event)"><select id="menukey" onchange="fillMenu()">${rows.map(x=>`<option value="${esc(x.key)}">${esc(x.key)} · ${esc(x.label)}</option>`).join('')}</select><input id="menulabel" placeholder="متن دکمه" required><input id="menuemoji" placeholder="Custom Emoji ID (اختیاری)"><select id="menustyle"><option value="primary">آبی</option><option value="success">سبز</option><option value="danger">قرمز</option></select><input id="menuorder" type="number" min="0" placeholder="ترتیب"><select id="menuactive"><option value="true">فعال</option><option value="false">غیرفعال</option></select><select id="menuwide"><option value="false">دوستونه</option><option value="true">تمام‌عرض</option></select><button>ذخیره دکمه</button></form><p class="muted">روی تلگرام‌هایی که رنگ/Custom Emoji را پشتیبانی نکنند، نمایش جایگزین استفاده می‌شود.</p>`;if(name==='products'){let cats=await api('categories');html+=`<form class="row" onsubmit="saveProduct(event)"><select id="cat">${cats.map(c=>`<option value="${c.id}">${esc(c.title)}</option>`).join('')}</select><input id="sku" placeholder="SKU" required><input id="title" placeholder="نام محصول" required><input id="price" type="number" min="1" placeholder="قیمت به واحد خرد" required><input id="cost" type="number" min="0" placeholder="هزینه تمام‌شده (اختیاری)"><input id="stock" type="number" min="0" placeholder="موجودی (خالی=نامحدود)"><button>افزودن محصول</button></form><div class="row"><input id="pid" type="number" placeholder="شناسه محصول"><input id="newprice" type="number" min="1" placeholder="قیمت جدید"><input id="newstock" type="number" min="0" placeholder="موجودی جدید"><button onclick="updateProduct()">به‌روزرسانی قیمت/موجودی</button></div>`}if(name==='categories')html+=`<form class="row" onsubmit="saveCategory(event)"><input id="ckey" placeholder="کلید" required><input id="ctitle" placeholder="نام دسته" required><input id="corder" type="number" placeholder="ترتیب" value="0"><button>افزودن دسته‌بندی</button></form><div class="row"><input id="cid" type="number" placeholder="شناسه دسته"><input id="cnewtitle" placeholder="نام جدید"><input id="cneworder" type="number" placeholder="ترتیب جدید"><button onclick="updateCategory()">ویرایش</button></div>`;html+=table(rows);if(name==='orders')html+=`<p class="muted">برای اقدام شناسه سفارش را وارد کنید.</p><div class="row"><input id="oid" type="number" placeholder="شناسه سفارش"><input id="note" placeholder="یادداشت تحویل"><button onclick="doOrder('deliver')">ثبت تحویل دستی</button><button class="secondary" onclick="doOrder('cancel')">لغو / بازپرداخت</button></div>`;if(name==='deposits')html+='<p class="muted">فقط پس از راستی‌آزمایی مستقل وصول وجه approve کنید.</p><div class="row"><input id="did" type="number" placeholder="شناسه درخواست"><input id="ref" placeholder="مرجع تسویه واقعی"><button onclick="approveDeposit()">تأیید و ثبت واریز</button></div>';if(name==='tickets')html+='<div class="row"><input id="tid" type="number" placeholder="شناسه تیکت"><input id="reply" placeholder="پاسخ"><button onclick="replyTicket()">ارسال پاسخ</button></div>';if(name==='users')html+='<div class="row"><input id="uq" placeholder="جستجوی شناسه/نام کاربری"><button onclick="searchUsers()">جستجو</button><input id="uid" type="number" placeholder="شناسه داخلی کاربر"><button onclick="setBlock(true)">مسدودسازی</button><button class="secondary" onclick="setBlock(false)">رفع مسدودی</button></div>';if(name==='withdrawals')html+='<div class="row"><input id="wid" type="number" placeholder="شناسه برداشت"><input id="wref" placeholder="مرجع پرداخت واقعی (تأیید)"><button onclick="resolveW(true)">تأیید پس از پرداخت</button><button class="secondary" onclick="resolveW(false)">رد و آزادسازی</button></div>';if(name==='admins')html+='<div class="row"><input id="aid" type="number" placeholder="شناسه تلگرام"><select id="role"><option>catalog</option><option>support</option><option>finance</option><option>owner</option></select><button onclick="saveAdmin()">ثبت مدیر</button></div><p class="muted">توکن وب در این نسخه دسترسی مالک دارد؛ نقش‌ها در سامانهٔ بات ثبت می‌شوند ولی مرزبندی دسترسی وب هنوز مستقل نشده است.</p>';if(name==='settings')html+='<div class="row"><select id="skey"><option>shop_name</option><option>welcome_message</option><option>support_channel</option><option>referral_bps</option><option>default_fee_bps</option><option>profit_bps</option></select><input id="svalue" placeholder="مقدار"><button onclick="saveSetting()">ذخیره</button></div>';document.querySelector('#panel').innerHTML=html;if(name==='menu')fillMenu()}catch(e){alert(e.message)}}function fillMenu(){let b=(data.menu||[]).find(x=>x.key===document.querySelector('#menukey').value);if(!b)return;document.querySelector('#menulabel').value=b.label;document.querySelector('#menuemoji').value=b.icon_custom_emoji_id||'';document.querySelector('#menustyle').value=b.style;document.querySelector('#menuorder').value=b.sort_order;document.querySelector('#menuactive').value=String(b.active);document.querySelector('#menuwide').value=String(b.wide)}async function saveMenu(e){e.preventDefault();try{let key=document.querySelector('#menukey').value;await api('menu/'+encodeURIComponent(key),{method:'PATCH',body:JSON.stringify({label:document.querySelector('#menulabel').value,style:document.querySelector('#menustyle').value,icon_custom_emoji_id:document.querySelector('#menuemoji').value||null,sort_order:+document.querySelector('#menuorder').value,active:document.querySelector('#menuactive').value==='true',wide:document.querySelector('#menuwide').value==='true'})});show('menu')}catch(e){alert(e.message)}}async function saveProduct(e){e.preventDefault();try{await api('products',{method:'POST',body:JSON.stringify({category_id:+document.querySelector('#cat').value,sku:document.querySelector('#sku').value,title:document.querySelector('#title').value,price_minor:+document.querySelector('#price').value,cost_minor:document.querySelector('#cost').value===''?null:+document.querySelector('#cost').value,stock:document.querySelector('#stock').value===''?null:+document.querySelector('#stock').value,active:true,min_qty:1})});show('products')}catch(x){alert(x.message)}}async function updateProduct(){try{let body={};let price=document.querySelector('#newprice').value,stock=document.querySelector('#newstock').value;if(price!=='')body.price_minor=+price;if(stock!=='')body.stock=+stock;await api(`products/${+document.querySelector('#pid').value}/inventory`,{method:'PATCH',body:JSON.stringify(body)});show('products')}catch(e){alert(e.message)}}async function saveCategory(e){e.preventDefault();try{await api('categories',{method:'POST',body:JSON.stringify({key:document.querySelector('#ckey').value,title:document.querySelector('#ctitle').value,sort_order:+document.querySelector('#corder').value,active:true})});show('categories')}catch(e){alert(e.message)}}async function updateCategory(){try{let id=+document.querySelector('#cid').value;let c=data.categories.find(x=>x.id===id);if(!c)throw Error('شناسه دسته در فهرست نیست');await api(`categories/${id}`,{method:'PATCH',body:JSON.stringify({key:c.key,title:document.querySelector('#cnewtitle').value||c.title,sort_order:document.querySelector('#cneworder').value===''?c.sort_order:+document.querySelector('#cneworder').value,active:c.active})});show('categories')}catch(e){alert(e.message)}}async function doOrder(a){try{let id=+document.querySelector('#oid').value;if(a==='deliver')await api(`orders/${id}/deliver`,{method:'POST',body:JSON.stringify({note:document.querySelector('#note').value})});else await api(`orders/${id}/cancel`,{method:'POST'});show('orders')}catch(e){alert(e.message)}}async function approveDeposit(){try{await api(`deposits/${+document.querySelector('#did').value}/approve`,{method:'POST',body:JSON.stringify({provider_reference:document.querySelector('#ref').value})});show('deposits')}catch(e){alert(e.message)}}async function replyTicket(){try{await api(`tickets/${+document.querySelector('#tid').value}/reply`,{method:'POST',body:JSON.stringify({message:document.querySelector('#reply').value})});show('tickets')}catch(e){alert(e.message)}}async function searchUsers(){try{let q=encodeURIComponent(document.querySelector('#uq').value);let rows=await api('users?q='+q);document.querySelector('#panel').insertAdjacentHTML('beforeend',table(rows))}catch(e){alert(e.message)}}async function setBlock(blocked){try{await api(`users/${+document.querySelector('#uid').value}/block`,{method:'POST',body:JSON.stringify({blocked})});show('users')}catch(e){alert(e.message)}}async function resolveW(approve){try{await api(`withdrawals/${+document.querySelector('#wid').value}/resolve`,{method:'POST',body:JSON.stringify({approve,settlement_reference:document.querySelector('#wref').value})});show('withdrawals')}catch(e){alert(e.message)}}async function saveAdmin(){try{await api('admins',{method:'POST',body:JSON.stringify({telegram_id:+document.querySelector('#aid').value,role:document.querySelector('#role').value})});show('admins')}catch(e){alert(e.message)}}async function saveSetting(){try{await api('settings/'+document.querySelector('#skey').value,{method:'PUT',body:JSON.stringify({value:document.querySelector('#svalue').value})});show('settings')}catch(e){alert(e.message)}}</script></html>'''
