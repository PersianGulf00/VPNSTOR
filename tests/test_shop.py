import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.db.models import Base, User, Category, Product, Order, DepositRequest
from app.services.ledger import post, balance
from app.services.shop import create_order, pay_wallet, cancel_order, request_deposit, approve_deposit, ShopError
@pytest.fixture
async def session():
    e=create_async_engine("sqlite+aiosqlite:///:memory:")
    async with e.begin() as c: await c.run_sync(Base.metadata.create_all)
    maker=async_sessionmaker(e,expire_on_commit=False)
    async with maker() as s:
        u=User(telegram_id=99);c=Category(key="digital",title="Digital");s.add_all([u,c]);await s.flush()
        p=Product(category_id=c.id,sku="sku1",title="Service",price_minor=25000,stock=3,min_qty=1,max_qty=2);s.add(p);await s.flush()
        s.info.update(user_id=u.id,product_id=p.id)
        yield s
    await e.dispose()
@pytest.mark.asyncio
async def test_order_pay_cancel_refund_and_inventory(session):
    u=await session.get(User,session.info['user_id']);pid=session.info['product_id']
    order=await create_order(session,u,pid,2);await session.commit()
    assert (await session.get(Product,pid)).stock==1
    with pytest.raises(ShopError): await pay_wallet(session,u,order.id)
    await post(session,idempotency_key="fund",reference="settled-ref",currency="IRT",postings=[("user",str(u.id),60000),("system","deposit-clearing",-60000)])
    await session.commit()
    await pay_wallet(session,u,order.id);await session.commit()
    with pytest.raises(ShopError): await pay_wallet(session,u,order.id)
    assert order.status=="processing" and await balance(session,"user",u.id,"IRT")==10000
    await cancel_order(session,order.id,"admin");await session.commit()
    assert order.status=="refunded" and await balance(session,"user",u.id,"IRT")==60000
    assert (await session.get(Product,pid)).stock==3
    with pytest.raises(ShopError): await cancel_order(session,order.id,"admin")
@pytest.mark.asyncio
async def test_unpaid_cancel_returns_reservation(session):
    u=await session.get(User,session.info['user_id']);pid=session.info['product_id']
    o=await create_order(session,u,pid);await session.commit()
    await cancel_order(session,o.id,"user",u.id);await session.commit()
    assert o.status=="cancelled" and (await session.get(Product,pid)).stock==3
@pytest.mark.asyncio
async def test_manual_deposit_requires_reference_and_is_single_use(session):
    u=await session.get(User,session.info['user_id']);d=await request_deposit(session,u,15000);await session.commit()
    with pytest.raises(ShopError): await approve_deposit(session,d.id,"admin","")
    await approve_deposit(session,d.id,"admin","bank-settlement-abc");await session.commit()
    assert await balance(session,"user",u.id,"IRT")==15000
    with pytest.raises(ShopError): await approve_deposit(session,d.id,"admin","bank-settlement-abc")
@pytest.mark.asyncio
async def test_stock_and_quantity_limits(session):
    u=await session.get(User,session.info['user_id']);pid=session.info['product_id']
    with pytest.raises(ShopError): await create_order(session,u,pid,4)
    await create_order(session,u,pid,2)
    with pytest.raises(ShopError): await create_order(session,u,pid,2)
from app.services.shop import request_withdrawal, resolve_withdrawal
@pytest.mark.asyncio
async def test_withdrawal_reserve_reject_and_approval(session):
    u=await session.get(User,session.info['user_id'])
    await post(session,idempotency_key="withdraw-test-fund",reference="verified",currency="IRT",postings=[("user",str(u.id),50000),("system","deposit-clearing",-50000)])
    await session.commit()
    w=await request_withdrawal(session,u,20000,"bank-account-x");await session.commit()
    assert await balance(session,"user",u.id,"IRT")==30000
    await resolve_withdrawal(session,w.id,False,"admin");await session.commit()
    assert w.status=="rejected" and await balance(session,"user",u.id,"IRT")==50000
    w2=await request_withdrawal(session,u,15000,"bank-account-x");await session.commit()
    await resolve_withdrawal(session,w2.id,True,"admin","paid-ref-8765");await session.commit()
    assert w2.status=="paid" and await balance(session,"user",u.id,"IRT")==35000
    with pytest.raises(ShopError): await resolve_withdrawal(session,w2.id,True,"admin","paid-ref-8765")
from app.services.shop import add_ticket, reply_ticket
@pytest.mark.asyncio
async def test_ticket_create_and_reply(session):
    u=await session.get(User,session.info['user_id'])
    ticket=await add_ticket(session,u,"مشکل سفارش","لطفاً بررسی شود")
    await session.commit()
    await reply_ticket(session,ticket.id,"admin","در حال بررسی")
    await session.commit()
    assert ticket.status=="answered" and len(ticket.messages)==2
@pytest.mark.asyncio
async def test_referral_reward_only_once_after_internal_payment(session):
    referrer=User(telegram_id=100);u=await session.get(User,session.info['user_id']);session.add(referrer);await session.flush();u.referrer_id=referrer.id
    await post(session,idempotency_key="referral-fund",reference="seed",currency="IRT",postings=[("user",str(u.id),30000),("system","deposit-clearing",-30000)])
    await session.commit()
    o=await create_order(session,u,session.info['product_id']);await session.commit()
    await pay_wallet(session,u,o.id);await session.commit()
    assert await balance(session,"user",referrer.id,"IRT")==1250
from app.services.shop import ensure_user
@pytest.mark.asyncio
async def test_user_registration_and_blocking(session):
    u=await ensure_user(session,123456,"alice")
    assert u.telegram_id==123456 and u.referral_code
    u.blocked=True;await session.commit()
    with pytest.raises(ShopError): await ensure_user(session,123456,"alice")
