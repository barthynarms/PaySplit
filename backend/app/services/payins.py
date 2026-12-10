"""Turn a verified Paystack charge.success event into a pay-in and ledger entries."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.integrations.paystack import PaystackClient
from app.models import Account, Payin, User
from app.services.ledger import get_external_account, post_transaction
from app.services.notifications import notify_user
from app.services.split_execution import SplitExecutionError, execute_split_run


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
    payin = Payin(
        user_id=account.user_id,
        account_id=account.id,
        provider_reference=reference,
        amount_kobo=amount,
    )
    db.add(payin)
    db.flush()
    post_transaction(
        db,
        kind="payin",
        reference=f"payin:{reference}",
        entries=[(account.id, amount), (external.id, -amount)],
    )
    user = db.get(User, account.user_id)
    if user is not None:
        notify_user(
            db,
            user=user,
            type="payin_received",
            title="Payment received",
            body=f"{format_naira(amount)} was received in your PaySplit account.",
        )
    # Persist the pay-in before attempting auto-split so split failures never roll back a credit.
    db.commit()

    if user is not None:
        try:
            execute_split_run(
                db,
                user=user,
                paystack=paystack,
                trigger="auto",
                payin_id=payin.id,
                input_kobo=amount,
            )
        except SplitExecutionError as exc:
            if exc.status_code == 422:
                notify_user(
                    db,
                    user=user,
                    type="split_skipped",
                    title="Auto-split skipped",
                    body=f"Your {format_naira(amount)} payment was credited, but auto-split could not run: {exc}",
                )
                db.commit()
    return "credited"
