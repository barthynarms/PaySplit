import uuid

import pytest

from app.deps import get_paystack
from app.models import User
from tests.helpers import FakePaystack, auth

BODY = {"first_name": "Ada", "last_name": "Obi", "phone": "+2348100000000"}


@pytest.fixture()
def api(client, session):
    from app.main import app

    fake = FakePaystack()
    app.dependency_overrides[get_paystack] = lambda: fake
    uid = uuid.uuid4()
    session.add(User(id=uid, email="ada@example.com", kyc_status="verified"))
    session.commit()
    yield client, session, fake, uid
    app.dependency_overrides.pop(get_paystack, None)


def test_setup_requires_verified_kyc(client, session):
    uid = uuid.uuid4()
    session.add(User(id=uid, email="x@example.com", kyc_status="none"))
    session.commit()
    assert client.post("/accounts/setup", json=BODY, headers=auth(uid, email="x@example.com")).status_code == 403


def test_setup_creates_collection_and_savings(api):
    client, _, fake, uid = api
    resp = client.post("/accounts/setup", json=BODY, headers=auth(uid))
    assert resp.status_code == 200
    accounts = {a["type"]: a for a in resp.json()["accounts"]}
    assert accounts["collection"]["account_number"] == "9930000123"
    assert accounts["collection"]["bank_name"] == "Test Bank"
    assert accounts["savings"]["balance_kobo"] == 0
    assert fake.created[0]["email"] == "ada@example.com"


def test_setup_twice_is_idempotent(api):
    client, _, fake, uid = api
    client.post("/accounts/setup", json=BODY, headers=auth(uid))
    resp = client.post("/accounts/setup", json=BODY, headers=auth(uid))
    assert resp.status_code == 200 and len(resp.json()["accounts"]) == 2
    assert len(fake.created) == 1  # Paystack was only called once


def test_provider_error_returns_502(api):
    client, _, fake, uid = api
    from app.integrations.paystack import PaystackError

    def boom(**kw):
        raise PaystackError("nope")

    fake.get_or_create_customer = boom
    assert client.post("/accounts/setup", json=BODY, headers=auth(uid)).status_code == 502


def test_invalid_phone_is_422(api):
    client, _, _, uid = api
    assert client.post("/accounts/setup", json={**BODY, "phone": "abc"}, headers=auth(uid)).status_code == 422


def test_list_accounts_requires_login_and_shows_balances(api):
    client, _, _, uid = api
    assert client.get("/accounts").status_code == 401
    client.post("/accounts/setup", json=BODY, headers=auth(uid))
    assert len(client.get("/accounts", headers=auth(uid)).json()["accounts"]) == 2
