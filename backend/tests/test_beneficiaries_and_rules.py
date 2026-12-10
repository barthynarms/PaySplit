import uuid

import pytest

from app.deps import get_paystack
from app.models import SplitRule, SplitRun, User
from tests.helpers import FakePaystack, auth


@pytest.fixture()
def api(client, session):
    from app.main import app

    fake = FakePaystack()
    app.dependency_overrides[get_paystack] = lambda: fake
    uid = uuid.uuid4()
    session.add(User(id=uid, email="ada@example.com", kyc_status="none"))
    session.commit()
    yield client, session, fake, uid
    app.dependency_overrides.pop(get_paystack, None)


def test_unverified_user_can_manage_beneficiaries_and_rules(api):
    client, _, fake, uid = api
    headers = auth(uid)

    banks = client.get("/banks", headers=headers)
    assert banks.status_code == 200 and len(banks.json()["banks"]) == 2

    res = client.post(
        "/banks/resolve",
        json={"bank_code": "058", "account_number": "0123456789"},
        headers=headers,
    )
    assert res.status_code == 200 and res.json()["account_name"] == "ADA OBI"

    ben = client.post(
        "/beneficiaries",
        json={"name": "Mom", "bank_code": "058", "account_number": "0123456789"},
        headers=headers,
    )
    assert ben.status_code == 201
    ben_id = ben.json()["id"]
    assert ben.json()["paystack_recipient_code"] == "RCP_1"
    assert len(fake.recipient_calls) == 1

    dup = client.post(
        "/beneficiaries",
        json={"name": "Mom 2", "bank_code": "058", "account_number": "0123456789"},
        headers=headers,
    )
    assert dup.status_code == 409

    rule = client.post(
        "/split-rules",
        json={
            "name": "Monthly Salary",
            "cycle_day": 25,
            "items": [
                {"destination": "beneficiary", "beneficiary_id": ben_id, "kind": "fixed", "amount_kobo": 10_000_000},
                {"destination": "savings", "kind": "percent", "basis_points": 2000},
            ],
        },
        headers=headers,
    )
    assert rule.status_code == 201
    rule_id = rule.json()["id"]
    assert len(rule.json()["items"]) == 2

    # Cannot delete a beneficiary referenced by an active rule
    assert client.delete(f"/beneficiaries/{ben_id}", headers=headers).status_code == 409

    # Preview calculation
    prev = client.post(
        "/split-rules/preview",
        json={"rule_id": rule_id, "amount_kobo": 60_000_000},
        headers=headers,
    )
    assert prev.status_code == 200
    assert [a["amount_kobo"] for a in prev.json()["allocations"]] == [10_000_000, 12_000_000]
    assert prev.json()["unallocated_kobo"] == 38_000_000


def test_split_rule_validation_and_versioning_after_runs(api):
    client, session, _, uid = api
    headers = auth(uid)

    # Percentages > 100% rejected
    bad = client.post(
        "/split-rules",
        json={
            "name": "Bad",
            "items": [
                {"destination": "savings", "kind": "percent", "basis_points": 6000},
                {"destination": "savings", "kind": "percent", "basis_points": 5000},
            ],
        },
        headers=headers,
    )
    assert bad.status_code == 422

    r1 = client.post(
        "/split-rules",
        json={
            "name": "Rule v1",
            "items": [{"destination": "savings", "kind": "percent", "basis_points": 1000}],
        },
        headers=headers,
    ).json()

    # Simulate an existing run on r1
    session.add(
        SplitRun(
            user_id=uid,
            rule_id=uuid.UUID(r1["id"]),
            cycle_key="2026-11",
            trigger="manual",
            status="completed",
            input_kobo=1_000_000,
        )
    )
    session.commit()

    # Updating items on a rule with runs creates a new version and preserves audit history
    r2 = client.put(
        f"/split-rules/{r1['id']}",
        json={
            "name": "Rule v2",
            "items": [{"destination": "savings", "kind": "percent", "basis_points": 2500}],
        },
        headers=headers,
    )
    assert r2.status_code == 200
    assert r2.json()["id"] != r1["id"]
    assert r2.json()["active"] is True
    assert session.get(SplitRule, uuid.UUID(r1["id"])).active is False
    # Old rule cannot be deleted
    assert client.delete(f"/split-rules/{r1['id']}", headers=headers).status_code == 409
