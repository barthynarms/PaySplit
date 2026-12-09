import pytest

from app.models import Account
from app.services.ledger import LedgerError, get_balance, post_transaction


def make_accounts(session):
    collection, external = Account(type="collection"), Account(type="external")
    session.add_all([collection, external])
    session.flush()
    return collection, external


def test_payin_updates_balances(session):
    collection, external = make_accounts(session)
    post_transaction(
        session,
        kind="payin",
        reference="payin-1",
        entries=[(collection.id, 600_000_00), (external.id, -600_000_00)],
    )
    assert get_balance(session, collection.id) == 600_000_00
    assert get_balance(session, external.id) == -600_000_00


def test_unbalanced_transaction_is_rejected(session):
    collection, external = make_accounts(session)
    with pytest.raises(LedgerError):
        post_transaction(
            session,
            kind="payin",
            reference="bad",
            entries=[(collection.id, 100), (external.id, -99)],
        )
    assert get_balance(session, collection.id) == 0


def test_same_reference_is_not_applied_twice(session):
    collection, external = make_accounts(session)
    entries = [(collection.id, 500), (external.id, -500)]
    first = post_transaction(session, kind="payin", reference="r1", entries=entries)
    second = post_transaction(session, kind="payin", reference="r1", entries=entries)
    assert first.id == second.id
    assert get_balance(session, collection.id) == 500


def test_floats_and_zero_rejected(session):
    collection, external = make_accounts(session)
    with pytest.raises(LedgerError):
        post_transaction(session, kind="x", reference="f", entries=[(collection.id, 1.5), (external.id, -1.5)])
    with pytest.raises(LedgerError):
        post_transaction(session, kind="x", reference="z", entries=[(collection.id, 0), (external.id, 0)])
