"""Turn a verified Paystack charge.success event into a pay-in and ledger entries."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.integrations.paystack import PaystackClient
from app.models import Account, Notification, Payin
from app.services.ledger import get_external_account, post_transaction


def format_naira(kobo: int) -> str:
    return f"\u20a6{kobo // 100:,}.{kobo % 100:02d}"  # integer math only, no floats


def process_charge_success(db: Session, data: dict, paystack: PaystackClient) -> str:
    """Return one of: credited | duplicate | ignored | rejected.

    May raise PaystackError (transient): the caller should answer 5xx so Paystack retries.
    """
    authorization = data.get("authorization") or {}
    channel = data.get("channel") or authorization.get("channel")
    if channel != "dedicated_nuban":
        return "ignored"  # card payments etc. are not salary pay-ins

    reference = data.get("reference")
    amount = data.get("amount")
    if (
        not isinstance(reference, str)
        or not reference
        or not isinstance(amount, int)
        or isinstance(amount, bool)
        or amount <= 0
        or data.get("currency", "NGN") != "NGN"
    ):
        return "rejected"

    receiver = authorization.get("receiver_bank_account_number")
    account = None
    if receiver:
        account = db.scalar(
            select(Account).where(Account.account_number == receiver, Account.type == "collection")
        )
    if account is None:
        return "ignored"

    if db.scalar(select(Payin).where(Payin.provider_reference == reference)) is not None:
        return "duplicate"

    if settings.paystack_verify_charges:
        verified = paystack.verify_transaction(reference)
        if (
            verified.get("status") != "success"
            or verified.get("amount") != amount
            or verified.get("currency", "NGN") != "NGN"
        ):
            return "rejected"

    external = get_external_account(db)
    db.add(
        Payin(
            user_id=account.user_id,
            account_id=account.id,
            provider_reference=reference,
            amount_kobo=amount,
        )
    )
    db.flush()
    post_transaction(
        db,
        kind="payin",
        reference=f"payin:{reference}",
        entries=[(account.id, amount), (external.id, -amount)],
    )
    db.add(
        Notification(
            user_id=account.user_id,
            type="payin_received",
            title="Payment received",
            body=f"{format_naira(amount)} was received in your PaySplit account.",
        )
    )
    # Day 3: trigger the split run for this pay-in here.
    return "credited"
