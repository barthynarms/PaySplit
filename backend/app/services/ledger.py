"""Ledger helpers. Every business event is one transaction whose entries sum to zero."""
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import LedgerEntry, LedgerTransaction


class LedgerError(ValueError):
    pass


def post_transaction(
    session: Session,
    *,
    kind: str,
    reference: str,
    entries: list[tuple[uuid.UUID, int]],
) -> LedgerTransaction:
    """Record a balanced transaction. Safe to call twice with the same reference.

    If the reference already exists, the existing transaction is returned and nothing
    is written. The UNIQUE constraint on `reference` is the final guard against races:
    callers should treat an IntegrityError as "someone else already recorded this".
    """
    if len(entries) < 2:
        raise LedgerError("a transaction needs at least two entries")
    for _, amount in entries:
        if not isinstance(amount, int) or isinstance(amount, bool) or amount == 0:
            raise LedgerError("entry amounts must be non-zero integers (kobo)")
    if sum(amount for _, amount in entries) != 0:
        raise LedgerError("entries must sum to zero")

    existing = session.scalar(
        select(LedgerTransaction).where(LedgerTransaction.reference == reference)
    )
    if existing is not None:
        return existing

    txn = LedgerTransaction(kind=kind, reference=reference)
    session.add(txn)
    session.flush()
    session.add_all(
        LedgerEntry(ledger_txn_id=txn.id, account_id=account_id, amount_kobo=amount)
        for account_id, amount in entries
    )
    session.flush()
    return txn


def get_balance(session: Session, account_id: uuid.UUID) -> int:
    total = session.scalar(
        select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0)).where(
            LedgerEntry.account_id == account_id
        )
    )
    return int(total)


def get_external_account(session: Session):
    """Return the single system 'external' account (the outside world), creating it once."""
    from app.models import Account

    account = session.scalar(select(Account).where(Account.type == "external"))
    if account is None:
        account = Account(type="external")
        session.add(account)
        session.flush()
    return account
