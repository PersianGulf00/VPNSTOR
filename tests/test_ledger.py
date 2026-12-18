import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.db.models import Base
from app.services.ledger import post, balance, LedgerError
@pytest.fixture
async def session():
    e=create_async_engine("sqlite+aiosqlite:///:memory:")
    async with e.begin() as c: await c.run_sync(Base.metadata.create_all)
    maker=async_sessionmaker(e,expire_on_commit=False)
    async with maker() as s: yield s
    await e.dispose()
@pytest.mark.asyncio
async def test_balanced_ledger_and_idempotency(session):
    await post(session,idempotency_key="deposit-1",reference="p1",currency="IRT",postings=[("user","42",2500),("system","clearing",-2500)])
    await session.commit()
    assert await balance(session,"user",42,"IRT")==2500
    with pytest.raises(LedgerError): await post(session,idempotency_key="deposit-1",reference="p1",currency="IRT",postings=[("user","42",2500),("system","clearing",-2500)])
@pytest.mark.asyncio
async def test_unbalanced_rejected(session):
    with pytest.raises(LedgerError): await post(session,idempotency_key="bad",reference="x",currency="IRT",postings=[("user","1",100),("system","x",-90)])
