"""Turn a verified Paystack charge.success event into a pay-in and ledger entries."""

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.integrations.paystack import PaystackClient
from app.models import Account, Payin, User
from app.services.ledger import get_external_account, post_transaction
from app.services.notifications import notify_user
from app.services.split_execution import (
    SplitExecutionError,
    execute_split_run,
)

logger = logging.getLogger(__name__)


def format_naira(kobo: int) -> str:
    """Format integer kobo as Nigerian naira without using floats."""
    return f"\u20a6{kobo // 100:,}.{kobo % 100:02d}"


def _notify_safely(
    db: Session,
    *,
    user: User,
    type: str,
    title: str,
    body: str,
) -> None:
    """Send a notification without affecting an already completed payment."""

    try:
        notify_user(
            db,
            user=user,
            type=type,
            title=title,
            body=body,
        )
        db.commit()

    except Exception:
        db.rollback()
        logger.exception(
            "Could not create notification for user %s",
            user.id,
        )


def process_charge_success(
    db: Session,
    data: dict,
    paystack: PaystackClient,
) -> str:
    """Process a verified Paystack dedicated-account payment.

    Returns one of:
        credited
        duplicate
        ignored
        rejected

    A successful pay-in and its ledger entries are committed before
    notifications or automatic split execution are attempted.
    """

    authorization = data.get("authorization") or {}

    channel = data.get("channel") or authorization.get("channel")

    # Only dedicated NUBAN payments are treated as salary deposits.
    if channel != "dedicated_nuban":
        return "ignored"

    reference = data.get("reference")
    amount = data.get("amount")

    if (
        not isinstance(reference, str)
        or not reference.strip()
        or not isinstance(amount, int)
        or isinstance(amount, bool)
        or amount <= 0
        or data.get("currency", "NGN") != "NGN"
    ):
        return "rejected"

    reference = reference.strip()

    receiver = authorization.get("receiver_bank_account_number")

    if not receiver:
        return "ignored"

    account = db.scalar(
        select(Account).where(
            Account.account_number == receiver,
            Account.type == "collection",
        )
    )

    if account is None:
        return "ignored"

    # Quick duplicate check. The database unique constraint remains
    # the final protection against simultaneous webhook requests.
    existing_payin = db.scalar(
        select(Payin).where(Payin.provider_reference == reference)
    )

    if existing_payin is not None:
        return "duplicate"

    # Verify the transaction directly with Paystack when enabled.
    if settings.paystack_verify_charges:
        verified = paystack.verify_transaction(reference)

        if (
            verified.get("status") != "success"
            or verified.get("amount") != amount
            or verified.get("currency", "NGN") != "NGN"
        ):
            return "rejected"

    # Save the salary credit and ledger transaction atomically.
    try:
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
            entries=[
                (account.id, amount),
                (external.id, -amount),
            ],
        )

        user_id = account.user_id
        payin_id = payin.id

        # Commit the financial transaction before any notification
        # or automatic split processing.
        db.commit()

    except IntegrityError:
        db.rollback()

        # Another webhook request may have recorded this reference first.
        existing_payin = db.scalar(
            select(Payin).where(Payin.provider_reference == reference)
        )

        if existing_payin is not None:
            return "duplicate"

        # This was a different database integrity problem.
        raise

    except Exception:
        db.rollback()
        raise

    # Retrieve the user after the financial transaction is committed.
    user = db.get(User, user_id)

    if user is None:
        logger.warning(
            "Pay-in %s was credited, but user %s was not found.",
            payin_id,
            user_id,
        )
        return "credited"

    # Notifications are separate from the financial transaction.
    _notify_safely(
        db,
        user=user,
        type="payin_received",
        title="Payment received",
        body=(f"{format_naira(amount)} was received in your PaySplit account."),
    )

    # Attempt the automatic split after the salary has been credited.
    try:
        execute_split_run(
            db,
            user=user,
            paystack=paystack,
            trigger="auto",
            payin_id=payin_id,
            input_kobo=amount,
        )

    except SplitExecutionError as exc:
        db.rollback()

        logger.warning(
            "Automatic split failed for pay-in %s: %s",
            payin_id,
            exc,
        )

        _notify_safely(
            db,
            user=user,
            type="split_skipped",
            title="Automatic split not completed",
            body=(
                f"Your {format_naira(amount)} payment was "
                "successfully credited, but the automatic "
                f"split could not run: {exc}"
            ),
        )

    except Exception:
        db.rollback()

        logger.exception(
            "Unexpected automatic split error for pay-in %s",
            payin_id,
        )

        _notify_safely(
            db,
            user=user,
            type="split_skipped",
            title="Automatic split needs attention",
            body=(
                f"Your {format_naira(amount)} payment was "
                "successfully credited, but an unexpected error "
                "prevented the automatic split. Please check your "
                "PaySplit dashboard or contact support."
            ),
        )

    return "credited"
