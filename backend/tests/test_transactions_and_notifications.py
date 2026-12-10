import uuid

import pytest

from app.deps import get_paystack
from app.models import Account, Beneficiary, Notification, Payin, SplitRule, SplitRuleItem, User
from app.services.ledger import get_external_account, post_transaction
from tests.helpers import FakePaystack, auth


@pytest.fixture()
def seeded(client, session):
    from app.main import app

    fake = FakePaystack()
    app.dependency_overrides[get_paystack] = lambda: fake

    uid = uuid.uuid4()
    user = User(id=uid, email="ada@example.com", full_name="Ada <Obi>", kyc_status="verified")
    session.add(user)
    session.flush()
    collection = Account(user_id=uid, type="collection", account_number="9930000123", bank_name="Test Bank")
    savings = Account(user_id=uid, type="savings")
    ben = Beneficiary(
        user_id=uid,
        name="=Brother",
        bank_code="058",
        account_number="0123456789",
        paystack_recipient_code="RCP_1",
    )
    session.add_all([collection, savings, ben])
    session.flush()

    rule = SplitRule(user_id=uid, name="Main", active=True, cycle_day=1)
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
                amount_kobo=5_000_000,
            ),
            SplitRuleItem(
                rule_id=rule.id,
                position=2,
                destination="savings",
                kind="fixed",
                amount_kobo=10_000_000,
            ),
        ]
    )
    ext = get_external_account(session)
    payin = Payin(user_id=uid, account_id=collection.id, provider_reference="ps_ref_1", amount_kobo=20_000_000)
    session.add(payin)
    post_transaction(
        session,
        kind="payin",
        reference="payin:ps_ref_1",
        entries=[(collection.id, 20_000_000), (ext.id, -20_000_000)],
    )
    session.add(Notification(user_id=uid, type="payin_received", title="Payment received", body="Credited"))
    session.commit()

    yield client, session, user, payin
    app.dependency_overrides.pop(get_paystack, None)


def test_transactions_receipts_statements_notifications_and_profile(seeded):
    client, _, user, payin = seeded
    headers = auth(user.id)

    # Run a split so we have payin + savings_move + transfer
    run_resp = client.post("/splits/run", json={"cycle_key": "2026-12"}, headers=headers)
    assert run_resp.status_code == 200
    tr_id = run_resp.json()["transfers"][0]["id"]

    txns = client.get("/transactions", headers=headers)
    assert txns.status_code == 200
    assert txns.json()["total"] == 3

    only_transfers = client.get("/transactions?type=transfer", headers=headers).json()
    assert only_transfers["total"] == 1

    # Per-transaction detail & HTML/TXT receipt (escapes HTML)
    detail = client.get(f"/transactions/transfer/{tr_id}", headers=headers)
    assert detail.status_code == 200 and len(detail.json()["ledger_entries"]) == 2

    html_receipt = client.get(f"/transactions/transfer/{tr_id}/receipt?format=html", headers=headers)
    assert html_receipt.status_code == 200
    assert "Ada &lt;Obi&gt;" in html_receipt.text

    txt_receipt = client.get(f"/transactions/payin/{payin.id}/receipt?format=txt", headers=headers)
    assert txt_receipt.status_code == 200 and "PAYSPLIT TRANSACTION RECEIPT" in txt_receipt.text

    # Statement & CSV export (formula injection guarded)
    stmt = client.get("/statements", headers=headers)
    assert stmt.status_code == 200
    assert stmt.json()["summary"]["total_payins_kobo"] == 20_000_000
    assert stmt.json()["summary"]["total_saved_kobo"] == 10_000_000
    assert stmt.json()["summary"]["total_transfers_kobo"] == 5_000_000

    csv_resp = client.get("/statements/export", headers=headers)
    assert csv_resp.status_code == 200 and "text/csv" in csv_resp.headers["content-type"]
    assert "Transfer to =Brother" in csv_resp.text

    # Notifications
    notifs = client.get("/notifications", headers=headers).json()
    assert notifs["unread_count"] >= 1
    first_id = notifs["notifications"][0]["id"]
    assert client.post(f"/notifications/{first_id}/read", headers=headers).json()["read"] is True
    assert client.post("/notifications/read-all", headers=headers).status_code == 200
    assert client.get("/notifications", headers=headers).json()["unread_count"] == 0

    # Profile update
    updated = client.patch("/me", json={"full_name": "Adaeze Obi"}, headers=headers)
    assert updated.status_code == 200 and updated.json()["full_name"] == "Adaeze Obi"
