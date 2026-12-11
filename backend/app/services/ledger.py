"""Ledger helpers.

Every business event is recorded as one balanced transaction whose entries
sum to zero. Amounts are stored as integer kobo.
"""

import uuid
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import LedgerEntry, LedgerTransaction


class LedgerError(ValueError):
    """Raised when a ledger transaction is invalid or inconsistent."""


def _validate_entries(entries: list[tuple[uuid.UUID, int]]) -> None:
    """Validate the entries before writing them to the ledger."""

    if len(entries) < 2:
        raise LedgerError("A transaction needs at least two entries.")

    account_ids = []

    for account_id, amount in entries:
        if not isinstance(amount, int) or isinstance(amount, bool):
            raise LedgerError("Entry amounts must be integers in kobo.")

        if amount == 0:
            raise LedgerError("Ledger entry amounts cannot be zero.")

        account_ids.append(account_id)

    if len(account_ids) != len(set(account_ids)):
        raise LedgerError("An account cannot appear more than once in one transaction.")

    if sum(amount for _, amount in entries) != 0:
        raise LedgerError("Ledger transaction entries must sum to zero.")


def _get_existing_transaction(
    session: Session,
    reference: str,
) -> LedgerTransaction | None:
    """Find an existing ledger transaction using its unique reference."""

    return session.scalar(
        select(LedgerTransaction).where(LedgerTransaction.reference == reference)
    )


def _validate_existing_transaction(
    session: Session,
    existing: LedgerTransaction,
    *,
    kind: str,
    entries: list[tuple[uuid.UUID, int]],
) -> None:
    """Ensure an existing reference represents the same business event."""

    if existing.kind != kind:
        raise LedgerError(
            f"Ledger reference '{existing.reference}' already exists "
            "with a different transaction kind."
        )

    existing_entries = session.scalars(
        select(LedgerEntry).where(LedgerEntry.ledger_txn_id == existing.id)
    ).all()

    existing_movements = Counter(
        (entry.account_id, entry.amount_kobo) for entry in existing_entries
    )

    requested_movements = Counter(entries)

    if existing_movements != requested_movements:
        raise LedgerError(
            f"Ledger reference '{existing.reference}' already exists "
            "with different transaction entries."
        )


def post_transaction(
    session: Session,
    *,
    kind: str,
    reference: str,
    entries: list[tuple[uuid.UUID, int]],
) -> LedgerTransaction:
    """Record a balanced ledger transaction.

    Calling this function again with the same reference and identical
    transaction details returns the existing transaction without writing
    duplicate entries.

    Reusing a reference with different transaction details raises
    LedgerError.

    The database UNIQUE constraint on the reference remains the final
    protection against concurrent duplicate inserts.
    """

    if not isinstance(kind, str) or not kind.strip():
        raise LedgerError("Transaction kind is required.")

    if not isinstance(reference, str) or not reference.strip():
        raise LedgerError("Transaction reference is required.")

    _validate_entries(entries)

    # First check whether this business event has already been recorded.
    existing = _get_existing_transaction(session, reference)

    if existing is not None:
        _validate_existing_transaction(
            session,
            existing,
            kind=kind,
            entries=entries,
        )
        return existing

    try:
        # A savepoint allows us to recover from a duplicate-reference
        # IntegrityError without leaving the entire session unusable.
        with session.begin_nested():
            transaction = LedgerTransaction(
                kind=kind,
                reference=reference,
            )

            session.add(transaction)
            session.flush()

            ledger_entries = [
                LedgerEntry(
                    ledger_txn_id=transaction.id,
                    account_id=account_id,
                    amount_kobo=amount,
                )
                for account_id, amount in entries
            ]

            session.add_all(ledger_entries)
            session.flush()

        return transaction

    except IntegrityError:
        # Another request may have inserted the same reference first.
        existing = _get_existing_transaction(session, reference)

        if existing is None:
            # The database error was caused by something other than
            # a duplicate reference, so let the caller handle it.
            raise

        _validate_existing_transaction(
            session,
            existing,
            kind=kind,
            entries=entries,
        )

        return existing


def get_balance(
    session: Session,
    account_id: uuid.UUID,
) -> int:
    """Return an account's ledger balance in integer kobo."""

    total = session.scalar(
        select(
            func.coalesce(
                func.sum(LedgerEntry.amount_kobo),
                0,
            )
        ).where(LedgerEntry.account_id == account_id)
    )

    return int(total)


def get_external_account(session: Session):
    """Return the single system external account, creating it if necessary.

    The database's unique partial index prevents more than one external
    account from being created, including during concurrent requests.
    """

    from app.models import Account

    account = session.scalar(select(Account).where(Account.type == "external"))

    if account is not None:
        return account

    try:
        with session.begin_nested():
            account = Account(type="external")
            session.add(account)
            session.flush()

        return account

    except IntegrityError:
        # Another request may have created the external account first.
        account = session.scalar(select(Account).where(Account.type == "external"))

        if account is None:
            raise

        return account
