"""PaySplit database models.

Rules that apply everywhere:
- Money is stored as integer kobo (BigInteger). Never floats.
- Percentages are stored as basis points (10% = 1000).
- Constraints are enforced in the database, not only in Python.
"""
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(constraint_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


JsonType = JSON().with_variant(JSONB(), "postgresql")


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    """id should equal the auth provider's user id (e.g. Supabase auth user id)."""

    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    email: Mapped[str] = mapped_column(String(320))
    full_name: Mapped[str | None] = mapped_column(String(200))
    kyc_status: Mapped[str] = mapped_column(String(20), default="none")
    created_at: Mapped[datetime] = _created()
    __table_args__ = (
        UniqueConstraint("email", name="email"),
        CheckConstraint(
            "kyc_status IN ('none','pending','verified','failed')", name="kyc_status"
        ),
    )


class KycRecord(Base):
    """Never store the full NIN/BVN. Keep only the last 4 digits."""

    __tablename__ = "kyc_records"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    provider_ref: Mapped[str | None] = mapped_column(String(100))
    id_type: Mapped[str] = mapped_column(String(10))  # NIN | BVN
    id_last4: Mapped[str | None] = mapped_column(String(4))
    liveness_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[datetime] = _created()


class Account(Base):
    """Ledger account. 'external' is one system account representing the outside world.

    For a user's collection account, provider_ref is the Paystack customer code and
    account_number / bank_name describe the Paystack dedicated virtual account.
    """

    __tablename__ = "accounts"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    type: Mapped[str] = mapped_column(String(20))
    provider_ref: Mapped[str | None] = mapped_column(String(100))
    account_number: Mapped[str | None] = mapped_column(String(20))
    bank_name: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = _created()
    __table_args__ = (
        CheckConstraint("type IN ('collection','savings','external')", name="type"),
        UniqueConstraint("user_id", "type", name="user_type"),
        UniqueConstraint("account_number", name="account_number"),
        Index(
            "uq_accounts_one_external",
            "type",
            unique=True,
            postgresql_where=text("type = 'external'"),
            sqlite_where=text("type = 'external'"),
        ),
    )


class Payin(Base):
    __tablename__ = "payins"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))
    provider_reference: Mapped[str] = mapped_column(String(150))
    amount_kobo: Mapped[int] = mapped_column(BigInteger)
    received_at: Mapped[datetime] = _created()
    __table_args__ = (
        UniqueConstraint("provider_reference", name="provider_reference"),
        CheckConstraint("amount_kobo > 0", name="amount_positive"),
    )


class LedgerTransaction(Base):
    """One business event. Its entries must always sum to zero."""

    __tablename__ = "ledger_transactions"
    id: Mapped[uuid.UUID] = _pk()
    kind: Mapped[str] = mapped_column(String(30))  # payin | split_transfer | savings_move
    reference: Mapped[str] = mapped_column(String(150))
    created_at: Mapped[datetime] = _created()
    __table_args__ = (UniqueConstraint("reference", name="reference"),)


class LedgerEntry(Base):
    """Signed amount. Balance of an account = SUM(amount_kobo)."""

    __tablename__ = "ledger_entries"
    id: Mapped[uuid.UUID] = _pk()
    ledger_txn_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ledger_transactions.id"))
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))
    amount_kobo: Mapped[int] = mapped_column(BigInteger)
    __table_args__ = (CheckConstraint("amount_kobo <> 0", name="amount_nonzero"),)


class Beneficiary(Base):
    __tablename__ = "beneficiaries"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(200))
    bank_code: Mapped[str] = mapped_column(String(20))
    account_number: Mapped[str] = mapped_column(String(20))
    account_name: Mapped[str | None] = mapped_column(String(200))
    paystack_recipient_code: Mapped[str | None] = mapped_column(String(100))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SplitRule(Base):
    __tablename__ = "split_rules"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    cycle_day: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (CheckConstraint("cycle_day BETWEEN 1 AND 28", name="cycle_day"),)


class SplitRuleItem(Base):
    __tablename__ = "split_rule_items"
    id: Mapped[uuid.UUID] = _pk()
    rule_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("split_rules.id"))
    position: Mapped[int] = mapped_column(Integer)
    destination: Mapped[str] = mapped_column(String(20))  # beneficiary | savings
    beneficiary_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("beneficiaries.id"))
    kind: Mapped[str] = mapped_column(String(10))  # fixed | percent
    amount_kobo: Mapped[int | None] = mapped_column(BigInteger)
    basis_points: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (
        UniqueConstraint("rule_id", "position", name="rule_position"),
        CheckConstraint(
            "(kind = 'fixed' AND amount_kobo > 0 AND basis_points IS NULL) OR "
            "(kind = 'percent' AND basis_points BETWEEN 1 AND 10000 AND amount_kobo IS NULL)",
            name="amount_matches_kind",
        ),
        CheckConstraint(
            "(destination = 'beneficiary' AND beneficiary_id IS NOT NULL) OR "
            "(destination = 'savings')",
            name="destination_valid",
        ),
    )


class SplitRun(Base):
    """One execution of a rule. UNIQUE(user_id, cycle_key) means a cycle can never run twice."""

    __tablename__ = "split_runs"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    rule_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("split_rules.id"))
    payin_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payins.id"))
    cycle_key: Mapped[str] = mapped_column(String(20))  # e.g. "2026-12"
    trigger: Mapped[str] = mapped_column(String(10))  # auto | manual
    status: Mapped[str] = mapped_column(String(20), default="pending")
    input_kobo: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = _created()
    __table_args__ = (UniqueConstraint("user_id", "cycle_key", name="user_cycle"),)


class Transfer(Base):
    """Use this row's id as the Paystack transfer reference (the idempotency key)."""

    __tablename__ = "transfers"
    id: Mapped[uuid.UUID] = _pk()
    split_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("split_runs.id"))
    rule_item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("split_rule_items.id"))
    beneficiary_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("beneficiaries.id"))
    amount_kobo: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    provider_transfer_code: Mapped[str | None] = mapped_column(String(100))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    __table_args__ = (
        UniqueConstraint("split_run_id", "rule_item_id", name="run_item"),
        CheckConstraint("amount_kobo > 0", name="amount_positive"),
    )


class WebhookEvent(Base):
    """Store every provider webhook first; the unique key makes replays harmless."""

    __tablename__ = "webhook_events"
    id: Mapped[uuid.UUID] = _pk()
    provider: Mapped[str] = mapped_column(String(30))
    event_ref: Mapped[str] = mapped_column(String(150))
    payload: Mapped[dict] = mapped_column(JsonType)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    __table_args__ = (UniqueConstraint("provider", "event_ref", name="provider_event"),)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = _pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    type: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
