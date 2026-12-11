import hashlib
import hmac
import json
import uuid

import pytest
from sqlalchemy import select

from app.config import settings
from app.deps import get_paystack
from app.integrations.paystack import PaystackError
from app.models import (
    Account,
    Beneficiary,
    Notification,
    SplitRule,
    SplitRuleItem,
    SplitRun,
    Transfer,
    User,
)
from app.services.ledger import get_balance, get_external_account, post_transaction
from tests.helpers import FakePaystack, auth


@pytest.fixture()
def setup(client, session, monkeypatch):
    from app.main import app

    monkeypatch.setattr(settings, "paystack_secret_key", "sk_test_x")
    monkeypatch.setattr(settings, "paystack_webhook_secret", "")
    monkeypatch.setattr(settings, "paystack_verify_charges", False)
    monkeypatch.setattr(settings, "cron_secret", "cron-secret-123")

    fake = FakePaystack()
    app.dependency_overrides[get_paystack] = lambda: fake

    uid = uuid.uuid4()
    user = User(
        id=uid, email="ada@example.com", full_name="Ada Obi", kyc_status="verified"
    )
    session.add(user)
    session.flush()
    collection = Account(
        user_id=uid,
        type="collection",
        account_number="9930000123",
        bank_name="Test Bank",
    )
    savings = Account(user_id=uid, type="savings")
    ben = Beneficiary(
        user_id=uid,
        name="Mother",
        bank_code="058",
        account_number="0123456789",
        account_name="Mother Obi",
        paystack_recipient_code="RCP_mom",
    )
    session.add_all([collection, savings, ben])
    session.flush()

    rule = SplitRule(user_id=uid, name="Salary Split", active=True, cycle_day=1)
    session.add(rule)
    session.flush()
    session.add_all(
        [
            SplitRuleItem(
                rule_id=rule.id,
                position=1,
                destination="beneficiary",
                beneficiary_id=ben.id,
                kind="fixed",
                amount_kobo=10_000_000,
            ),
            SplitRuleItem(
                rule_id=rule.id,
                position=2,
                destination="savings",
                kind="percent",
                basis_points=2000,
            ),
        ]
    )
    session.commit()
    yield client, session, fake, user, collection, savings, ben, rule
    app.dependency_overrides.pop(get_paystack, None)


def _sign_post(client, payload):
    raw = json.dumps(payload).encode()
    sig = hmac.new(b"sk_test_x", raw, hashlib.sha512).hexdigest()
    return client.post(
        "/webhooks/paystack",
        content=raw,
        headers={"content-type": "application/json", "x-paystack-signature": sig},
    )


def test_manual_split_moves_savings_dispatches_transfer_and_blocks_double_run(setup):
    client, session, fake, user, collection, savings, ben, _ = setup
    ext = get_external_account(session)
    post_transaction(
        session,
        kind="payin",
        reference="payin:seed-1",
        entries=[(collection.id, 60_000_000), (ext.id, -60_000_000)],
    )
    session.commit()

    headers = auth(user.id)
    upcoming = client.get("/splits/upcoming", headers=headers)
    assert upcoming.status_code == 200
    assert upcoming.json()["already_ran_this_cycle"] is False
    assert len(upcoming.json()["estimated_allocations"]) == 2

    resp = client.post("/splits/run", json={"cycle_key": "2026-12"}, headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "processing"
    assert body["total_allocated_kobo"] == 22_000_000
    assert body["unallocated_kobo"] == 38_000_000
    assert len(body["transfers"]) == 1
    tr_id = body["transfers"][0]["id"]

    # Paystack transfer used transfer.id as reference
    assert fake.transfer_calls[0]["reference"] == tr_id
    assert fake.transfer_calls[0]["amount_kobo"] == 10_000_000

    session.expire_all()
    assert get_balance(session, savings.id) == 12_000_000
    assert get_balance(session, collection.id) == 38_000_000

    # Double run for same cycle_key is rejected
    dup = client.post("/splits/run", json={"cycle_key": "2026-12"}, headers=headers)
    assert dup.status_code == 409

    # Transfer success webhook completes the split run and notifies user
    wh = _sign_post(
        client,
        {
            "event": "transfer.success",
            "data": {
                "id": 101,
                "reference": tr_id,
                "transfer_code": "TRF_1",
                "amount": 10_000_000,
                "currency": "NGN",
            },
        },
    )
    assert wh.status_code == 200 and wh.json() == {"status": "processed"}

    run_detail = client.get(f"/splits/runs/{body['id']}", headers=headers).json()
    assert run_detail["status"] == "completed"
    assert run_detail["transfers"][0]["status"] == "success"
    notifs = session.scalars(
        select(Notification).where(Notification.user_id == user.id)
    ).all()
    assert any(n.type == "split_completed" for n in notifs)


def test_transfer_failure_reverses_ledger_and_retry_succeeds(setup):
    client, session, fake, user, collection, savings, _, _ = setup
    ext = get_external_account(session)
    post_transaction(
        session,
        kind="payin",
        reference="payin:seed-2",
        entries=[(collection.id, 60_000_000), (ext.id, -60_000_000)],
    )
    session.commit()

    headers = auth(user.id)
    run = client.post(
        "/splits/run", json={"cycle_key": "2026-10"}, headers=headers
    ).json()
    tr_id = run["transfers"][0]["id"]

    # Transfer fails asynchronously via webhook -> money returns to collection
    wh = _sign_post(
        client,
        {
            "event": "transfer.failed",
            "data": {
                "id": 202,
                "reference": tr_id,
                "reason": "Insufficient balance",
                "amount": 10_000_000,
                "currency": "NGN",
            },
        },
    )
    assert wh.status_code == 200 and wh.json() == {"status": "processed"}
    session.expire_all()
    assert get_balance(session, collection.id) == 48_000_000  # 60M - 12M savings

    # Duplicate failed webhook does not double-credit
    wh2 = _sign_post(
        client,
        {
            "event": "transfer.reversed",
            "data": {
                "id": 203,
                "reference": tr_id,
                "reason": "Reversed",
                "amount": 10_000_000,
                "currency": "NGN",
            },
        },
    )
    assert wh2.status_code == 200 and wh2.json() == {"status": "duplicate"}
    session.expire_all()
    assert get_balance(session, collection.id) == 48_000_000

    # Retry succeeds and debits collection back down to 38M
    retry_ref = f"{tr_id}-r2"
    fake.transfer_responses[retry_ref] = {
        "transfer_code": "TRF_retry",
        "status": "success",
    }
    retried = client.post(f"/transfers/{tr_id}/retry", headers=headers)
    assert retried.status_code == 200
    assert retried.json()["status"] == "success"
    assert retried.json()["attempts"] == 2
    session.expire_all()
    assert get_balance(session, collection.id) == 38_000_000


def test_transient_transfer_error_keeps_pending_and_reuses_same_reference(setup):
    client, session, fake, user, collection, _, _, _ = setup
    ext = get_external_account(session)
    post_transaction(
        session,
        kind="payin",
        reference="payin:seed-3",
        entries=[(collection.id, 60_000_000), (ext.id, -60_000_000)],
    )
    session.commit()

    fake.transfer_error = PaystackError("timeout")
    headers = auth(user.id)
    run = client.post(
        "/splits/run", json={"cycle_key": "2026-09"}, headers=headers
    ).json()
    tr_id = run["transfers"][0]["id"]
    assert run["transfers"][0]["status"] == "pending"

    fake.transfer_error = None
    fake.transfer_responses[tr_id] = {"transfer_code": "TRF_ok", "status": "success"}
    retried = client.post(f"/transfers/{tr_id}/retry", headers=headers)
    assert retried.status_code == 200
    assert retried.json()["status"] == "success"
    # Both attempts sent the exact same transfer.id reference
    assert [c["reference"] for c in fake.transfer_calls] == [tr_id, tr_id]


def test_payin_webhook_triggers_auto_split_and_cron_skips_completed(setup):
    client, session, fake, user, collection, savings, _, _ = setup

    wh = _sign_post(
        client,
        {
            "event": "charge.success",
            "data": {
                "id": 501,
                "reference": "payin-auto-1",
                "amount": 50_000_000,
                "currency": "NGN",
                "channel": "dedicated_nuban",
                "authorization": {
                    "channel": "dedicated_nuban",
                    "receiver_bank_account_number": "9930000123",
                },
            },
        },
    )
    assert wh.status_code == 200 and wh.json() == {"status": "credited"}
    session.expire_all()
    assert get_balance(session, savings.id) == 10_000_000  # 20% of 50M
    assert (
        get_balance(session, collection.id) == 30_000_000
    )  # 50M - 10M savings - 10M transfer

    # Cron endpoint requires valid secret and skips cycle already run
    assert client.post("/cron/run-splits").status_code == 401
    cron = client.post("/cron/run-splits", headers={"X-Cron-Secret": "cron-secret-123"})
    assert cron.status_code == 200
    assert cron.json()["skipped"] == 1 and cron.json()["executed"] == 0


def test_unverified_user_cannot_run_split(setup):
    client, session, _, user, collection, _, _, _ = setup
    user.kyc_status = "none"
    ext = get_external_account(session)
    post_transaction(
        session,
        kind="payin",
        reference="payin:unverified",
        entries=[(collection.id, 60_000_000), (ext.id, -60_000_000)],
    )
    session.commit()
    assert client.post("/splits/run", headers=auth(user.id)).status_code == 403


def test_pending_retry_after_failed_attempt_reuses_in_flight_reference(setup):
    client, session, fake, user, collection, _, _, _ = setup
    ext = get_external_account(session)
    post_transaction(
        session,
        kind="payin",
        reference="payin:seed-4",
        entries=[(collection.id, 60_000_000), (ext.id, -60_000_000)],
    )
    session.commit()

    headers = auth(user.id)

    # Attempt 1 fails hard (4xx): the reservation is returned.
    fake.transfer_error = PaystackError("bad recipient", status_code=400)
    run = client.post("/splits/run", json={"cycle_key": "2026-08"}, headers=headers).json()
    tr_id = run["transfers"][0]["id"]
    assert run["transfers"][0]["status"] == "failed"

    # Attempt 2 is ambiguous (network error): stays pending, reservation held.
    fake.transfer_error = PaystackError("timeout")
    retried = client.post(f"/transfers/{tr_id}/retry", headers=headers)
    assert retried.status_code == 200 and retried.json()["status"] == "pending"

    # Attempt 3 must reuse attempt 2's reference so Paystack cannot pay twice.
    fake.transfer_error = None
    fake.transfer_responses[f"{tr_id}-r2"] = {
        "transfer_code": "TRF_ok",
        "status": "success",
    }
    final = client.post(f"/transfers/{tr_id}/retry", headers=headers)
    assert final.status_code == 200
    assert final.json()["status"] == "success"
    assert [c["reference"] for c in fake.transfer_calls] == [
        tr_id,
        f"{tr_id}-r2",
        f"{tr_id}-r2",
    ]
    session.expire_all()
    # Exactly one reservation is held: 60M - 12M savings - 10M transfer.
    assert get_balance(session, collection.id) == 38_000_000


def test_deleted_beneficiary_is_never_paid(setup):
    client, session, fake, user, collection, _, ben, rule = setup
    ext = get_external_account(session)
    post_transaction(
        session,
        kind="payin",
        reference="payin:seed-5",
        entries=[(collection.id, 60_000_000), (ext.id, -60_000_000)],
    )
    session.commit()

    headers = auth(user.id)

    # Attempt 1 fails hard (4xx) so the transfer becomes retryable.
    fake.transfer_error = PaystackError("bad recipient", status_code=400)
    run = client.post("/splits/run", json={"cycle_key": "2026-07"}, headers=headers).json()
    tr_id = run["transfers"][0]["id"]
    assert run["transfers"][0]["status"] == "failed"

    # Deletion is blocked while the beneficiary is in an active rule, so pause
    # the rule first, then delete the beneficiary.
    assert (
        client.patch(f"/split-rules/{rule.id}", json={"active": False}, headers=headers).status_code
        == 200
    )
    assert client.delete(f"/beneficiaries/{ben.id}", headers=headers).status_code == 200

    # Reactivating the rule must be refused: its item points at a deleted beneficiary.
    reactivate = client.patch(f"/split-rules/{rule.id}", json={"active": True}, headers=headers)
    assert reactivate.status_code == 422

    # Retrying the old transfer must not pay the deleted beneficiary either.
    fake.transfer_error = None
    resp = client.post(f"/transfers/{tr_id}/retry", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["status"] == "failed"
    assert resp.json()["failure_reason"] == "Beneficiary record not found"
    session.expire_all()
    # 60M - 12M savings; the failed attempt's reservation was already returned.
    assert get_balance(session, collection.id) == 48_000_000


def test_reversal_after_success_is_verified_with_paystack(setup):
    client, session, fake, user, collection, _, _, _ = setup
    ext = get_external_account(session)
    post_transaction(
        session,
        kind="payin",
        reference="payin:seed-6",
        entries=[(collection.id, 60_000_000), (ext.id, -60_000_000)],
    )
    session.commit()

    headers = auth(user.id)
    run = client.post("/splits/run", json={"cycle_key": "2026-06"}, headers=headers).json()
    tr_id = run["transfers"][0]["id"]

    wh_success = _sign_post(
        client,
        {
            "event": "transfer.success",
            "data": {
                "id": 301,
                "reference": tr_id,
                "transfer_code": "TRF_1",
                "amount": 10_000_000,
                "currency": "NGN",
            },
        },
    )
    assert wh_success.status_code == 200 and wh_success.json() == {"status": "processed"}
    session.expire_all()
    assert get_balance(session, collection.id) == 38_000_000

    # A spurious reversal event (Paystack verification contradicts it) must not
    # move money: it is flagged for manual reconciliation instead.
    fake.transfer_verify_data = {"status": "success", "amount": 10_000_000, "currency": "NGN"}
    wh_spurious = _sign_post(
        client,
        {
            "event": "transfer.reversed",
            "data": {
                "id": 302,
                "reference": tr_id,
                "transfer_code": "TRF_1",
                "amount": 10_000_000,
                "currency": "NGN",
            },
        },
    )
    assert wh_spurious.status_code == 200
    assert wh_spurious.json() == {"status": "reconciliation_required"}
    session.expire_all()
    assert get_balance(session, collection.id) == 38_000_000

    # A genuine reversal (Paystack confirms it) returns the funds.
    fake.transfer_verify_data = {"status": "reversed", "amount": 10_000_000, "currency": "NGN"}
    wh_reversal = _sign_post(
        client,
        {
            "event": "transfer.reversed",
            "data": {
                "id": 303,
                "reference": tr_id,
                "transfer_code": "TRF_1",
                "amount": 10_000_000,
                "currency": "NGN",
            },
        },
    )
    assert wh_reversal.status_code == 200
    assert wh_reversal.json() == {"status": "processed"}
    session.expire_all()
    assert get_balance(session, collection.id) == 48_000_000


def test_manual_run_rejects_future_cycle_key(setup):
    client, session, _, user, collection, _, _, _ = setup
    ext = get_external_account(session)
    post_transaction(
        session,
        kind="payin",
        reference="payin:seed-7",
        entries=[(collection.id, 60_000_000), (ext.id, -60_000_000)],
    )
    session.commit()

    resp = client.post("/splits/run", json={"cycle_key": "2099-01"}, headers=auth(user.id))
    assert resp.status_code == 422
    session.expire_all()
    # Nothing was executed or reserved.
    assert get_balance(session, collection.id) == 60_000_000
