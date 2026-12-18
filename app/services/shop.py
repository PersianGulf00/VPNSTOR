from uuid import uuid4
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.models import User, Product, Order, DepositRequest, Ticket, ActivityLog, Payment
from app.services.ledger import post, balance, LedgerError

class ShopError(ValueError): pass

def track(): return "VS"+uuid4().hex[:12].upper()
async def ensure_user(s:AsyncSession, telegram_id:int, username:str|None=None)->User:
    user=await s.scalar(select(User).where(User.telegram_id==telegram_id))
    if user is None:
        user=User(telegram_id=telegram_id,username=username); s.add(user); await s.flush()
        s.add(ActivityLog(actor=f"telegram:{telegram_id}",action="user.register",object_type="user",object_id=str(user.id),data={}))
    elif user.blocked: raise ShopError("account blocked")
    return user
async def wallet_balance(s:AsyncSession,user_id:int,currency="IRT"):
    return await balance(s,"user",user_id,currency)
async def create_order(s:AsyncSession,user:User,product_id:int,quantity:int=1,details:dict|None=None)->Order:
    p=await s.scalar(select(Product).where(Product.id==product_id,Product.active.is_(True)).with_for_update())
    if p is None: raise ShopError("product unavailable")
    if not isinstance(quantity,int) or quantity<1 or quantity>1_000_000 or quantity < p.min_qty or (p.max_qty is not None and quantity>p.max_qty): raise ShopError("quantity out of allowed range")
    if p.price_minor*quantity>9_000_000_000_000_000_000: raise ShopError("order amount exceeds supported range")
    if p.stock is not None:
        if p.stock < quantity: raise ShopError("out of stock")
        p.stock-=quantity
    order=Order(tracking_code=track(),user_id=user.id,product_id=p.id,amount_minor=p.price_minor*quantity,
                cost_minor=(p.cost_minor*quantity if p.cost_minor is not None else None),status="awaiting_payment",payment_status="pending",details={**(details or {}),"quantity":quantity,"sku":p.sku,"product_title":p.title})
    s.add(order); await s.flush()
    s.add(ActivityLog(actor=f"telegram:{user.telegram_id}",action="order.create",object_type="order",object_id=str(order.id),data={"tracking":order.tracking_code,"amount":order.amount_minor}))
    return order
async def pay_wallet(s:AsyncSession,user:User,order_id:int)->Order:
    # Serialize spending for this account to prevent concurrent orders overdrawing its ledger balance.
    await s.scalar(select(User.id).where(User.id==user.id).with_for_update())
    order=await s.scalar(select(Order).where(Order.id==order_id,Order.user_id==user.id).with_for_update())
    if order is None: raise ShopError("order not found")
    if order.payment_status!="pending" or order.status!="awaiting_payment": raise ShopError("order is not payable")
    available=await wallet_balance(s,user.id,order.currency)
    if available<order.amount_minor: raise ShopError("insufficient wallet funds")
    await post(s,idempotency_key=f"order-pay:{order.id}",reference=order.tracking_code,currency=order.currency,
       postings=[("user",str(user.id),-order.amount_minor),("system","sales-clearing",order.amount_minor)])
    order.payment_status="paid"; order.status="processing"
    s.add(Payment(provider="wallet",provider_ref=f"wallet-order-{order.id}",order_id=order.id,amount_minor=order.amount_minor,status="paid"))
    # One referral reward per invited account, funded explicitly by the store marketing account.
    s.add(ActivityLog(actor=f"telegram:{user.telegram_id}",action="order.wallet_payment",object_type="order",object_id=str(order.id),data={"amount":order.amount_minor}))
    if user.referrer_id:
        from app.db.models import ReferralReward, StoreSetting
        prior=await s.scalar(select(ReferralReward.id).where(ReferralReward.referred_id==user.id))
        if not prior:
            configured=await s.get(StoreSetting,"referral_bps")
            bps=int(configured.value) if configured and configured.value.isdigit() else 500
            reward=order.amount_minor*bps//10000
            if reward>0:
                rr=ReferralReward(referrer_id=user.referrer_id,referred_id=user.id,amount_minor=reward,status="paid");s.add(rr);await s.flush()
                await post(s,idempotency_key=f"referral:{user.id}",reference=order.tracking_code,currency=order.currency,
                    postings=[("user",str(user.referrer_id),reward),("system","marketing-expense",-reward)])
    return order
async def cancel_order(s:AsyncSession,order_id:int,actor:str,user_id:int|None=None)->Order:
    q=select(Order).where(Order.id==order_id).with_for_update()
    order=await s.scalar(q)
    if order is None or (user_id is not None and order.user_id!=user_id): raise ShopError("order not found")
    if order.status in {"completed","cancelled","refunded"}: raise ShopError("order cannot be cancelled")
    if order.payment_status=="paid":
        if order.status in {"delivering"}: raise ShopError("delivery already started; admin review required")
        await post(s,idempotency_key=f"order-refund:{order.id}",reference=order.tracking_code,currency=order.currency,
          postings=[("system","sales-clearing",-order.amount_minor),("user",str(order.user_id),order.amount_minor)])
        order.payment_status="refunded"; order.status="refunded"
        s.add(Payment(provider="wallet_refund",provider_ref=f"wallet-refund-{order.id}",order_id=order.id,amount_minor=order.amount_minor,status="refunded"))
    else: order.status="cancelled"
    p=await s.scalar(select(Product).where(Product.id==order.product_id).with_for_update())
    qty=int((order.details or {}).get("quantity",1))
    if p and p.stock is not None: p.stock+=qty
    s.add(ActivityLog(actor=actor,action="order.cancel_or_refund",object_type="order",object_id=str(order.id),data={"status":order.status}))
    return order
async def request_deposit(s:AsyncSession,user:User,amount_minor:int)->DepositRequest:
    if amount_minor<10000 or amount_minor>10**12: raise ShopError("deposit amount must be between 10000 and 1000000000000 minor units")
    d=DepositRequest(user_id=user.id,amount_minor=amount_minor); s.add(d); await s.flush()
    s.add(ActivityLog(actor=f"telegram:{user.telegram_id}",action="deposit.request",object_type="deposit",object_id=str(d.id),data={"amount":amount_minor}))
    return d
async def approve_deposit(s:AsyncSession,request_id:int,actor:str,provider_reference:str)->DepositRequest:
    # This action records funds only when an administrator has independently verified settlement.
    d=await s.scalar(select(DepositRequest).where(DepositRequest.id==request_id).with_for_update())
    if not d: raise ShopError("deposit request not found")
    if d.status!="pending": raise ShopError("deposit already processed")
    if not provider_reference or len(provider_reference)>120: raise ShopError("settlement reference required")
    d.status="paid"; d.reference=provider_reference
    await post(s,idempotency_key=f"deposit:{d.id}",reference=provider_reference,currency="IRT",
      postings=[("user",str(d.user_id),d.amount_minor),("system","deposit-clearing",-d.amount_minor)])
    s.add(ActivityLog(actor=actor,action="deposit.approve",object_type="deposit",object_id=str(d.id),data={"reference":provider_reference,"amount":d.amount_minor}))
    return d
async def add_ticket(s:AsyncSession,user:User,subject:str,message:str,attachment_file_id:str|None=None)->Ticket:
    if not subject.strip() or (not message.strip() and not attachment_file_id) or len(subject)>160 or len(message)>4000: raise ShopError("invalid ticket text")
    item={"by":"user","text":message.strip()}
    if attachment_file_id: item["photo_file_id"]=attachment_file_id[:256]
    t=Ticket(user_id=user.id,subject=subject.strip(),messages=[item]);s.add(t);await s.flush()
    s.add(ActivityLog(actor=f"telegram:{user.telegram_id}",action="ticket.create",object_type="ticket",object_id=str(t.id),data={}))
    return t
async def reply_ticket(s:AsyncSession,ticket_id:int,actor:str,message:str)->Ticket:
    t=await s.scalar(select(Ticket).where(Ticket.id==ticket_id).with_for_update())
    if not t or t.status in {"closed"}: raise ShopError("ticket unavailable")
    t.messages=[*(t.messages or []),{"by":actor,"text":message[:4000]}]
    if actor!="user": t.status="answered"
    s.add(ActivityLog(actor=actor,action="ticket.reply",object_type="ticket",object_id=str(t.id),data={}))
    return t

async def request_withdrawal(s:AsyncSession,user:User,amount_minor:int,destination:str,currency="IRT"):
    from app.db.models import WithdrawalRequest
    await s.scalar(select(User.id).where(User.id==user.id).with_for_update())
    if amount_minor<10000 or amount_minor>10**12 or not destination or len(destination)>256:
        raise ShopError("invalid withdrawal amount or destination")
    available=await balance(s,"user",user.id,currency)
    if available<amount_minor: raise ShopError("insufficient available balance")
    w=WithdrawalRequest(user_id=user.id,amount_minor=amount_minor,destination=destination.strip(),currency=currency)
    s.add(w);await s.flush()
    await post(s,idempotency_key=f"withdraw-reserve:{w.id}",reference=f"withdraw:{w.id}",currency=currency,
      postings=[("user",str(user.id),-amount_minor),("system",f"withdraw-hold:{w.id}",amount_minor)])
    s.add(ActivityLog(actor=f"telegram:{user.telegram_id}",action="withdraw.request",object_type="withdrawal",object_id=str(w.id),data={"amount":amount_minor,"currency":currency}))
    return w
async def resolve_withdrawal(s:AsyncSession,withdrawal_id:int,approve:bool,actor:str,settlement_reference:str=""):
    from app.db.models import WithdrawalRequest
    w=await s.scalar(select(WithdrawalRequest).where(WithdrawalRequest.id==withdrawal_id).with_for_update())
    if not w or w.status!="pending": raise ShopError("withdrawal is not pending")
    if approve and (not settlement_reference or len(settlement_reference)>120): raise ShopError("settlement reference is required")
    if approve:
        await post(s,idempotency_key=f"withdraw-pay:{w.id}",reference=settlement_reference,currency=w.currency,
          postings=[("system",f"withdraw-hold:{w.id}",-w.amount_minor),("system","payout-clearing",w.amount_minor)])
        w.status="paid"
    else:
        await post(s,idempotency_key=f"withdraw-reject:{w.id}",reference=f"withdraw:{w.id}",currency=w.currency,
          postings=[("system",f"withdraw-hold:{w.id}",-w.amount_minor),("user",str(w.user_id),w.amount_minor)])
        w.status="rejected"
    s.add(ActivityLog(actor=actor,action=f"withdraw.{w.status}",object_type="withdrawal",object_id=str(w.id),data={"settlement_reference":settlement_reference if approve else ""}))
    return w
