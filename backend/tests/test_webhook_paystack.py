import hashlib
import hmac
import json
import time
import uuid

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.deps import get_paystack
from app.integrations.paystack import PaystackError
from app.models import Account, Notification, Payin, User, WebhookEvent
from app.services.ledger import get_balance
from tests.helpers import FakePaystack

SECRET = "sk_test_x"
ACCOUNT_NUMBER = "9930000123"


@pytest.fixture()
def setup(client, session, monkeypatch):
    from app.main import app

    monkeypatch.setattr(settings, "paystack_secret_key", SECRET)
    monkeypatch.setattr(settings, "paystack_webhook_secret", "")
    monkeypatch.setattr(settings, "paystack_verify_charges", True)
    fake = FakePaystack()
    app.dependency_overrides[get_paystack] = lambda: fake

    user = User(id=uuid.uuid4(), email="ada@example.com", kyc_status="verified")
    session.add(user)
    session.flush()
    collection = Account(user_id=user.id, type="collection", account_number=ACCOUNT_NUMBER)
    session.add(collection)
    session.commit()
    return client, session, fake, user, collection


def event(event_id=1, reference="ref1", amount=5_000_000, currency="NGN", account=ACCOUNT_NUMBER,
          channel="dedicated_nuban", name="charge.success"):
    return {
        "event": name,
        "data": {
            "id": event_id,
            "reference": reference,
            "amount": amount,
            "currency": currency,
            "channel": channel,
            "authorization": {"channel": channel, "receiver_bank_account_number": account},
        },
    }


def post(client, payload, sign=True, signature=None):
    raw = json.dumps(payload).encode()
    headers = {"content-type": "application/json"}
    if sign:
        headers["x-paystack-signature"] = signature or hmac.new(SECRET.encode(), raw, hashlib.sha512).hexdigest()
    return client.post("/webhooks/paystack", content=raw, headers=headers)


def ok_verify(fake, amount=5_000_000):
    fake.verify_data = {"status": "success", "amount": amount, "currency": "NGN"}


def payins(session):
    return session.scalar(select(func.count()).select_from(Payin))


def test_credits_the_collection_account_and_ledger(setup):
    client, session, fake, user, collection = setup
    ok_verify(fake)
    resp = post(client, event())
    assert resp.status_code == 200 and resp.json() == {"status": "credited"}
    session.expire_all()
    assert get_balance(session, collection.id) == 5_000_000
    external = session.scalar(select(Account).where(Account.type == "external"))
    assert get_balance(session, external.id) == -5_000_000
    assert session.scalar(select(Notification).where(Notification.user_id == user.id)).title == "Payment received"
    assert session.scalar(select(WebhookEvent)).processed_at is not None


def test_replaying_the_same_event_does_not_credit_twice(setup):
    client, session, fake, _, collection = setup
    ok_verify(fake)
    assert post(client, event()).json()["status"] == "credited"
    assert post(client, event()).json()["status"] == "duplicate"
    session.expire_all()
    assert get_balance(session, collection.id) == 5_000_000
    assert payins(session) == 1


def test_same_reference_in_a_different_event_does_not_credit_twice(setup):
    client, session, fake, _, collection = setup
    ok_verify(fake)
    post(client, event(event_id=1))
    assert post(client, event(event_id=2)).json()["status"] == "duplicate"
    session.expire_all()
    assert get_balance(session, collection.id) == 5_000_000


def test_bad_or_missing_signature_is_401_and_stores_nothing(setup):
    client, session, fake, *_ = setup
    ok_verify(fake)
    assert post(client, event(), sign=False).status_code == 401
    assert post(client, event(), signature="0" * 128).status_code == 401
    assert session.scalar(select(func.count()).select_from(WebhookEvent)) == 0
    assert payins(session) == 0


def test_unknown_account_is_ignored(setup):
    client, session, fake, *_ = setup
    ok_verify(fake)
    assert post(client, event(account="0000000000")).json()["status"] == "ignored"
    assert payins(session) == 0


def test_card_payments_are_not_pay_ins(setup):
    client, session, fake, *_ = setup
    ok_verify(fake)
    assert post(client, event(channel="card")).json()["status"] == "ignored"
    assert payins(session) == 0


def test_amount_mismatch_with_paystack_verification_is_rejected(setup):
    client, session, fake, _, collection = setup
    ok_verify(fake, amount=100)  # Paystack says a different amount
    assert post(client, event()).json()["status"] == "rejected"
    session.expire_all()
    assert get_balance(session, collection.id) == 0


def test_unsuccessful_verification_is_rejected(setup):
    client, session, fake, *_ = setup
    fake.verify_data = {"status": "failed", "amount": 5_000_000, "currency": "NGN"}
    assert post(client, event()).json()["status"] == "rejected"
    assert payins(session) == 0


def test_temporary_paystack_failure_returns_503_then_retry_succeeds(setup):
    client, session, fake, _, collection = setup
    fake.verify_error = PaystackError("down")
    assert post(client, event()).status_code == 503
    assert payins(session) == 0
    fake.verify_error = None
    ok_verify(fake)
    assert post(client, event()).json()["status"] == "credited"
    session.expire_all()
    assert get_balance(session, collection.id) == 5_000_000


@pytest.mark.parametrize("amount,currency", [(-5, "NGN"), (0, "NGN"), (10.5, "NGN"), (5_000_000, "USD")])
def test_invalid_amount_or_currency_is_rejected(setup, amount, currency):
    client, session, fake, *_ = setup
    ok_verify(fake)
    assert post(client, event(amount=amount, currency=currency)).json()["status"] == "rejected"
    assert payins(session) == 0


def test_other_events_are_stored_but_not_marked_processed(setup):
    client, session, *_ = setup
    resp = post(client, event(name="invoice.create", event_id=9, reference="inv1"))
    assert resp.status_code == 200
    row = session.scalar(select(WebhookEvent))
    assert row.event_ref == "invoice.create:9" and row.processed_at is None


def test_verification_can_be_turned_off_for_local_simulation(setup, monkeypatch):
    client, session, fake, _, collection = setup
    monkeypatch.setattr(settings, "paystack_verify_charges", False)
    assert post(client, event()).json()["status"] == "credited"  # fake.verify_data is None and never called


def test_new_style_signature_header_is_accepted(setup, monkeypatch):
    client, session, fake, *_ = setup
    ok_verify(fake)
    monkeypatch.setattr(settings, "paystack_webhook_secret", "whsec_abc")
    raw = json.dumps(event()).encode()
    t = int(time.time())
    sig = hmac.new(b"whsec_abc", str(t).encode() + b"." + raw, hashlib.sha512).hexdigest()
    resp = client.post(
        "/webhooks/paystack",
        content=raw,
        headers={"content-type": "application/json", "paystack-signature": f"t={t},v1=whk_1:{sig}"},
    )
    assert resp.status_code == 200 and resp.json()["status"] == "credited"

@pytest.mark.parametrize("status_code", [403, 404, 409, 422])
def test_auto_split_failure_does_not_reverse_successful_payin(
    setup, monkeypatch, status_code
):
    from app.services import payins as payins_service
    from app.services.split_execution import SplitExecutionError

    client, session, fake, user, collection = setup
    ok_verify(fake)

    def fail_split(*args, **kwargs):
        raise SplitExecutionError("Simulated split failure", status_code)

    monkeypatch.setattr(
        payins_service,
        "execute_split_run",
        fail_split,
    )

    response = post(client, event())

    # The successful payment must still be acknowledged.
    assert response.status_code == 200
    assert response.json() == {"status": "credited"}

    session.expire_all()

    # The pay-in must remain recorded.
    assert payins(session) == 1
    assert get_balance(session, collection.id) == 5_000_000

    # The user must receive a notification about the failed split.
    notification = session.scalar(
        select(Notification).where(
            Notification.user_id == user.id,
            Notification.type == "split_skipped",
        )
    )

    assert notification is not None
    assert notification.title == "Automatic split not completed"
    assert "successfully credited" in notification.body
