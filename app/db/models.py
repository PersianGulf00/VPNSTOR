from datetime import datetime, timezone
from sqlalchemy import String, Integer, BigInteger, Boolean, DateTime, ForeignKey, Numeric, JSON, UniqueConstraint, Index
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
class Base(DeclarativeBase): pass

def now(): return datetime.now(timezone.utc)
class User(Base):
    __tablename__="users"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int]=mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[str|None]=mapped_column(String(64))
    blocked: Mapped[bool]=mapped_column(Boolean, default=False)
    referral_code: Mapped[str]=mapped_column(String(24), unique=True, index=True, default=lambda: __import__('secrets').token_urlsafe(9))
    referrer_id: Mapped[int|None]=mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=now)
class Category(Base):
    __tablename__="categories"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    key: Mapped[str]=mapped_column(String(64), unique=True)
    title: Mapped[str]=mapped_column(String(120))
    sort_order: Mapped[int]=mapped_column(Integer, default=0)
    active: Mapped[bool]=mapped_column(Boolean, default=True)
class Product(Base):
    __tablename__="products"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    category_id: Mapped[int]=mapped_column(ForeignKey("categories.id"))
    sku: Mapped[str]=mapped_column(String(80), unique=True)
    title: Mapped[str]=mapped_column(String(160))
    description: Mapped[str]=mapped_column(String(2000), default="")
    price_minor: Mapped[int]=mapped_column(BigInteger)
    cost_minor: Mapped[int|None]=mapped_column(BigInteger, nullable=True)
    active: Mapped[bool]=mapped_column(Boolean, default=True)
    fulfillment: Mapped[str]=mapped_column(String(20), default="manual")
    stock: Mapped[int|None]=mapped_column(Integer, nullable=True)  # None = unlimited; finite inventory is reserved at order creation
    min_qty: Mapped[int]=mapped_column(Integer, default=1)
    max_qty: Mapped[int|None]=mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=now, onupdate=now)
class Order(Base):
    __tablename__="orders"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    tracking_code: Mapped[str]=mapped_column(String(32), unique=True, index=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"), index=True)
    product_id: Mapped[int]=mapped_column(ForeignKey("products.id"))
    amount_minor: Mapped[int]=mapped_column(BigInteger)
    cost_minor: Mapped[int|None]=mapped_column(BigInteger, nullable=True)
    currency: Mapped[str]=mapped_column(String(8), default="IRT")
    payment_status: Mapped[str]=mapped_column(String(24), default="pending")
    status: Mapped[str]=mapped_column(String(32), default="awaiting_payment")
    details: Mapped[dict]=mapped_column(JSON, default=dict)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=now)
class LedgerAccount(Base):
    __tablename__="ledger_accounts"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    owner_type: Mapped[str]=mapped_column(String(20))
    owner_id: Mapped[str]=mapped_column(String(80))
    currency: Mapped[str]=mapped_column(String(8))
    __table_args__=(UniqueConstraint("owner_type","owner_id","currency"),)
class LedgerTransaction(Base):
    __tablename__="ledger_transactions"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    idempotency_key: Mapped[str]=mapped_column(String(120), unique=True)
    reference: Mapped[str]=mapped_column(String(120))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=now)
class LedgerEntry(Base):
    __tablename__="ledger_entries"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[int]=mapped_column(ForeignKey("ledger_transactions.id"), index=True)
    account_id: Mapped[int]=mapped_column(ForeignKey("ledger_accounts.id"))
    # Signed minor units; each committed transaction must sum to zero per currency.
    amount_minor: Mapped[int]=mapped_column(BigInteger)
class Payment(Base):
    __tablename__="payments"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    provider: Mapped[str]=mapped_column(String(40))
    provider_ref: Mapped[str|None]=mapped_column(String(160), unique=True)
    order_id: Mapped[int]=mapped_column(ForeignKey("orders.id"), index=True)
    amount_minor: Mapped[int]=mapped_column(BigInteger)
    status: Mapped[str]=mapped_column(String(24), default="pending")
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=now)
class DepositRequest(Base):
    __tablename__="deposit_requests"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"), index=True)
    amount_minor: Mapped[int]=mapped_column(BigInteger)
    status: Mapped[str]=mapped_column(String(24), default="pending")
    reference: Mapped[str|None]=mapped_column(String(120), unique=True)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=now)
class WithdrawalRequest(Base):
    __tablename__="withdrawal_requests"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"), index=True)
    amount_minor: Mapped[int]=mapped_column(BigInteger)
    destination: Mapped[str]=mapped_column(String(256))
    currency: Mapped[str]=mapped_column(String(8), default="IRT")
    status: Mapped[str]=mapped_column(String(24), default="pending")
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=now)
class ReferralReward(Base):
    __tablename__="referral_rewards"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    referrer_id: Mapped[int]=mapped_column(ForeignKey("users.id"), index=True)
    referred_id: Mapped[int]=mapped_column(ForeignKey("users.id"), unique=True)
    amount_minor: Mapped[int]=mapped_column(BigInteger)
    status: Mapped[str]=mapped_column(String(24), default="pending")
class MenuButton(Base):
    __tablename__="menu_buttons"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    key: Mapped[str]=mapped_column(String(64), unique=True, index=True)
    label: Mapped[str]=mapped_column(String(80))
    style: Mapped[str]=mapped_column(String(12), default="primary")
    icon_custom_emoji_id: Mapped[str|None]=mapped_column(String(64), nullable=True)
    sort_order: Mapped[int]=mapped_column(Integer, default=0)
    active: Mapped[bool]=mapped_column(Boolean, default=True)
    wide: Mapped[bool]=mapped_column(Boolean, default=False)
class StoreSetting(Base):
    __tablename__="store_settings"
    key: Mapped[str]=mapped_column(String(100), primary_key=True)
    value: Mapped[str]=mapped_column(String(2000))
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=now, onupdate=now)
class Admin(Base):
    __tablename__="admins"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int]=mapped_column(BigInteger, unique=True, index=True)
    role: Mapped[str]=mapped_column(String(24), default="operator")
    active: Mapped[bool]=mapped_column(Boolean, default=True)
class ActivityLog(Base):
    __tablename__="activity_logs"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    actor: Mapped[str]=mapped_column(String(80), index=True)
    action: Mapped[str]=mapped_column(String(80), index=True)
    object_type: Mapped[str]=mapped_column(String(40))
    object_id: Mapped[str]=mapped_column(String(80))
    data: Mapped[dict]=mapped_column(JSON, default=dict)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=now)
class Ticket(Base):
    __tablename__="tickets"
    id: Mapped[int]=mapped_column(Integer, primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"), index=True)
    subject: Mapped[str]=mapped_column(String(160))
    status: Mapped[str]=mapped_column(String(24), default="open")
    messages: Mapped[list]=mapped_column(JSON, default=list)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=now)
