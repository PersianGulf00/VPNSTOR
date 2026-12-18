"""Append-only double-entry primitives. Balances are derived from entries, never mutable fields."""
from sqlalchemy import select, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.models import LedgerAccount, LedgerTransaction, LedgerEntry

class LedgerError(ValueError): pass

async def post(session: AsyncSession, *, idempotency_key: str, reference: str,
               currency: str, postings: list[tuple[str, str, int]]) -> int:
    """postings: (owner_type, owner_id, signed minor units); sum must be zero."""
    if not idempotency_key or len(idempotency_key) > 120: raise LedgerError("invalid idempotency key")
    if len(postings) < 2 or sum(x[2] for x in postings) != 0: raise LedgerError("unbalanced transaction")
    if any(not isinstance(a, int) or a == 0 for _,_,a in postings): raise LedgerError("invalid amount")
    if await session.scalar(select(LedgerTransaction.id).where(LedgerTransaction.idempotency_key==idempotency_key)):
        raise LedgerError("duplicate transaction")
    tx=LedgerTransaction(idempotency_key=idempotency_key, reference=reference)
    session.add(tx); await session.flush()
    for owner_type, owner_id, amount in postings:
        account=await session.scalar(select(LedgerAccount).where(LedgerAccount.owner_type==owner_type, LedgerAccount.owner_id==str(owner_id), LedgerAccount.currency==currency))
        if account is None:
            values={"owner_type":owner_type,"owner_id":str(owner_id),"currency":currency}
            dialect=session.get_bind().dialect.name
            if dialect=="postgresql": await session.execute(pg_insert(LedgerAccount).values(**values).on_conflict_do_nothing(index_elements=["owner_type","owner_id","currency"]))
            elif dialect=="sqlite": await session.execute(sqlite_insert(LedgerAccount).values(**values).on_conflict_do_nothing(index_elements=["owner_type","owner_id","currency"]))
            else: session.add(LedgerAccount(**values)); await session.flush()
            account=await session.scalar(select(LedgerAccount).where(LedgerAccount.owner_type==owner_type,LedgerAccount.owner_id==str(owner_id),LedgerAccount.currency==currency))
        session.add(LedgerEntry(transaction_id=tx.id, account_id=account.id, amount_minor=amount))
    return tx.id

async def balance(session: AsyncSession, owner_type: str, owner_id: str|int, currency: str) -> int:
    q=select(func.coalesce(func.sum(LedgerEntry.amount_minor),0)).join(LedgerAccount).where(LedgerAccount.owner_type==owner_type, LedgerAccount.owner_id==str(owner_id), LedgerAccount.currency==currency)
    return int(await session.scalar(q) or 0)
