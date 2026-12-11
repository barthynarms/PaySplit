"""Split execution, Paystack transfer dispatch, retries, and webhook reconciliation."""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.integrations.paystack import PaystackClient, PaystackError
from app.models import (
    Account,
    Beneficiary,
    SplitRule,
    SplitRuleItem,
    SplitRun,
    Transfer,
    User,
)
from app.services.ledger import get_balance, get_external_account, post_transaction
from app.services.notifications import notify_user
from app.services.split import RuleItem, SplitError, calculate_split


class SplitExecutionError(RuntimeError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def current_cycle_key(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m")


def _debit_ref(transfer: Transfer, attempt: int) -> str:
    return (
        f"transfer:{transfer.id}"
        if attempt <= 1
        else f"transfer:{transfer.id}:{attempt}"
    )


def _reversal_ref(
    transfer: Transfer,
    attempt: int,
    *,
    suffix: str | None = None,
) -> str:
    reference = f"transfer_rev:{transfer.id}:{max(attempt, 1)}"
    return f"{reference}:{suffix}" if suffix else reference


def _paystack_transfer_ref(
    transfer: Transfer, attempt: int, *, was_failed: bool
) -> str:
    """Paystack reference for this dispatch's transfer request.

    Paystack treats the reference as an idempotency key. When the previous
    attempt ended ambiguously (status "pending" after a network/5xx error),
    it may still be in flight at Paystack, so the retry must reuse that
    attempt's reference. Only a retry of a transfer Paystack has *confirmed*
    failed gets a fresh reference.

    `attempt` is the number of the call being made now, so the attempt that
    may still be in flight is `attempt - 1`.
    """
    if was_failed:
        # Paystack confirmed the previous attempt failed (or no transfer
        # request was ever made), so a fresh reference is safe.
        return str(transfer.id) if attempt <= 1 else f"{transfer.id}-r{attempt}"
    in_flight = attempt - 1
    return str(transfer.id) if in_flight <= 1 else f"{transfer.id}-r{in_flight}"


def _parse_transfer_id(reference: str | None) -> UUID | None:
    if not reference:
        return None
    raw_id = reference.split("-r", 1)[0]
    try:
        return UUID(raw_id)
    except (TypeError, ValueError):
        return None


def _reverse_transfer_ledger(
    db: Session,
    *,
    transfer: Transfer,
    collection: Account,
    external: Account,
    suffix: str | None = None,
) -> None:
    """Return reserved funds once for this attempt.

    The optional suffix is used when a transfer was first treated as successful,
    then Paystack later confirms that it was reversed. That is a distinct ledger
    event from an earlier failure notification for the same attempt.
    """
    post_transaction(
        db,
        kind="split_transfer_reversal",
        reference=_reversal_ref(transfer, transfer.attempts, suffix=suffix),
        entries=[
            (collection.id, transfer.amount_kobo),
            (external.id, -transfer.amount_kobo),
        ],
    )


def _recompute_run_status(db: Session, split_run: SplitRun) -> str:
    transfers = list(
        db.scalars(select(Transfer).where(Transfer.split_run_id == split_run.id))
    )
    if not transfers:
        split_run.status = "completed"
        return split_run.status

    statuses = {transfer.status for transfer in transfers}
    if "pending" in statuses or "processing" in statuses:
        split_run.status = "processing"
    elif statuses == {"success"}:
        split_run.status = "completed"
    elif "success" in statuses and "failed" in statuses:
        split_run.status = "partial_failure"
    elif statuses == {"failed"}:
        has_savings = (
            db.scalar(
                select(SplitRuleItem.id).where(
                    SplitRuleItem.rule_id == split_run.rule_id,
                    SplitRuleItem.destination == "savings",
                )
            )
            is not None
        )
        split_run.status = "partial_failure" if has_savings else "failed"
    else:
        split_run.status = "processing"
    return split_run.status


def _notify_transfer_failed(
    db: Session,
    *,
    user: User,
    transfer: Transfer,
    message: str,
) -> None:
    beneficiary = (
        db.get(Beneficiary, transfer.beneficiary_id)
        if transfer.beneficiary_id
        else None
    )
    target = beneficiary.name if beneficiary else "beneficiary"
    notify_user(
        db,
        user=user,
        type="transfer_failed",
        title="Transfer failed",
        body=f"Transfer to {target} failed: {message}",
    )


def _flag_reconciliation(
    db: Session,
    *,
    user: User,
    transfer: Transfer,
    message: str,
) -> str:
    transfer.failure_reason = message
    notify_user(
        db,
        user=user,
        type="transfer_reconciliation",
        title="Transfer requires reconciliation",
        body=(
            "We received transfer information that could not be safely matched "
            "to our records. Please contact support."
        ),
    )
    return "reconciliation_required"


def _webhook_details_match(transfer: Transfer, data: dict) -> bool:
    """Check the money fields supplied by Paystack before changing the ledger."""
    amount = data.get("amount")
    currency = data.get("currency")
    try:
        amount_matches = amount is not None and int(amount) == transfer.amount_kobo
    except (TypeError, ValueError):
        amount_matches = False
    return amount_matches and currency == "NGN"


def _verified_transfer_matches(
    transfer: Transfer, reference: str, verified: dict
) -> bool:
    try:
        amount_matches = int(verified.get("amount")) == transfer.amount_kobo
    except (TypeError, ValueError):
        amount_matches = False
    return (
        str(verified.get("reference") or "") == reference
        and amount_matches
        and str(verified.get("currency") or "").upper() == "NGN"
    )


def _dispatch_transfer(
    db: Session,
    *,
    transfer: Transfer,
    split_run: SplitRun,
    user: User,
    collection: Account,
    external: Account,
    paystack: PaystackClient,
) -> None:
    beneficiary = None
    if transfer.beneficiary_id is not None:
        beneficiary = db.scalar(
            select(Beneficiary).where(
                Beneficiary.id == transfer.beneficiary_id,
                Beneficiary.deleted_at.is_(None),
            )
        )
    if beneficiary is None:
        transfer.status = "failed"
        transfer.failure_reason = "Beneficiary record not found"
        db.commit()
        return

    was_failed = transfer.status == "failed"
    next_attempt = transfer.attempts + 1

    try:
        if not beneficiary.paystack_recipient_code:
            beneficiary.paystack_recipient_code = paystack.create_transfer_recipient(
                name=beneficiary.account_name or beneficiary.name,
                account_number=beneficiary.account_number,
                bank_code=beneficiary.bank_code,
            )
    except PaystackError as exc:
        if exc.status_code is not None and 400 <= exc.status_code < 500:
            transfer.status = "failed"
        transfer.failure_reason = str(exc)
        db.commit()
        return

    # Reserve funds before calling Paystack so concurrent runs cannot double-spend.
    if transfer.attempts == 0 or was_failed:
        post_transaction(
            db,
            kind="split_transfer",
            reference=_debit_ref(transfer, next_attempt),
            entries=[
                (collection.id, -transfer.amount_kobo),
                (external.id, transfer.amount_kobo),
            ],
        )

    transfer.attempts = next_attempt
    paystack_ref = _paystack_transfer_ref(transfer, next_attempt, was_failed=was_failed)
    db.commit()

    try:
        data = paystack.initiate_transfer(
            amount_kobo=transfer.amount_kobo,
            recipient_code=beneficiary.paystack_recipient_code,
            reference=paystack_ref,
            reason=f"PaySplit {split_run.cycle_key} - {beneficiary.name}",
        )
    except PaystackError as exc:
        if exc.status_code is not None and 400 <= exc.status_code < 500:
            transfer.status = "failed"
            transfer.failure_reason = str(exc)
            _reverse_transfer_ledger(
                db, transfer=transfer, collection=collection, external=external
            )
            _notify_transfer_failed(db, user=user, transfer=transfer, message=str(exc))
        else:
            # A network/5xx response is ambiguous. Keep the reservation and pending
            # state so a retry uses the same Paystack reference and cannot pay twice.
            transfer.status = "pending"
            transfer.failure_reason = str(exc)
        db.commit()
        return

    if data.get("transfer_code"):
        transfer.provider_transfer_code = str(data["transfer_code"])

    remote_status = str(data.get("status") or "pending").lower()
    if remote_status == "success":
        transfer.status = "success"
        transfer.failure_reason = None
    elif remote_status in ("failed", "reversed"):
        transfer.status = "failed"
        transfer.failure_reason = str(data.get("reason") or f"Transfer {remote_status}")
        _reverse_transfer_ledger(
            db, transfer=transfer, collection=collection, external=external
        )
        _notify_transfer_failed(
            db, user=user, transfer=transfer, message=transfer.failure_reason
        )
    else:
        transfer.status = "processing"
        transfer.failure_reason = None
    db.commit()


def execute_split_run(
    db: Session,
    *,
    user: User,
    paystack: PaystackClient,
    trigger: str,
    cycle_key: str | None = None,
    payin_id: UUID | None = None,
    input_kobo: int | None = None,
) -> SplitRun:
    """Execute the user's active split rule for a pay cycle."""
    if user.kyc_status != "verified":
        raise SplitExecutionError(
            "Complete identity verification before disbursing funds", 403
        )

    accounts = {
        account.type: account
        for account in db.scalars(select(Account).where(Account.user_id == user.id))
    }
    collection = accounts.get("collection")
    if collection is None:
        raise SplitExecutionError("Set up your PaySplit accounts first", 404)

    savings = accounts.get("savings")
    if savings is None:
        savings = Account(user_id=user.id, type="savings")
        db.add(savings)
        db.flush()

    rule = db.scalar(
        select(SplitRule).where(
            SplitRule.user_id == user.id, SplitRule.active.is_(True)
        )
    )
    if rule is None:
        raise SplitExecutionError("No active split rule found", 404)

    items = list(
        db.scalars(
            select(SplitRuleItem)
            .where(SplitRuleItem.rule_id == rule.id)
            .order_by(SplitRuleItem.position)
        )
    )
    if not items:
        raise SplitExecutionError("Active split rule has no items", 422)

    balance = get_balance(db, collection.id)
    amount = balance if input_kobo is None else input_kobo
    if amount <= 0 or balance < amount:
        raise SplitExecutionError(
            "Insufficient collection account balance for split", 422
        )

    try:
        split_result = calculate_split(
            amount,
            [
                RuleItem(
                    id=str(item.id),
                    position=item.position,
                    kind=item.kind,
                    amount_kobo=item.amount_kobo,
                    basis_points=item.basis_points,
                )
                for item in items
            ],
        )
    except SplitError as exc:
        raise SplitExecutionError(str(exc), 422) from None

    cycle = cycle_key or current_cycle_key()
    if cycle > current_cycle_key():
        # A future cycle key would reserve the cycle via the unique
        # constraint and block its real automatic split later.
        raise SplitExecutionError("Cannot run a split for a future cycle", 422)

    if (
        db.scalar(
            select(SplitRun.id).where(
                SplitRun.user_id == user.id, SplitRun.cycle_key == cycle
            )
        )
        is not None
    ):
        raise SplitExecutionError(f"Split already executed for cycle {cycle}", 409)

    split_run = SplitRun(
        user_id=user.id,
        rule_id=rule.id,
        payin_id=payin_id,
        cycle_key=cycle,
        trigger=trigger,
        status="processing",
        input_kobo=amount,
    )
    db.add(split_run)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise SplitExecutionError(
            f"Split already executed for cycle {cycle}", 409
        ) from None

    item_by_id = {str(item.id): item for item in items}
    transfers: list[Transfer] = []
    for allocation in split_result.allocations:
        item = item_by_id[allocation.item_id]
        if item.destination == "savings":
            post_transaction(
                db,
                kind="savings_move",
                reference=f"savings:{split_run.id}:{item.id}",
                entries=[
                    (collection.id, -allocation.amount_kobo),
                    (savings.id, allocation.amount_kobo),
                ],
            )
        else:
            transfer = Transfer(
                split_run_id=split_run.id,
                rule_item_id=item.id,
                beneficiary_id=item.beneficiary_id,
                amount_kobo=allocation.amount_kobo,
                status="pending",
            )
            db.add(transfer)
            transfers.append(transfer)

    db.commit()

    external = get_external_account(db)
    for transfer in transfers:
        _dispatch_transfer(
            db,
            transfer=transfer,
            split_run=split_run,
            user=user,
            collection=collection,
            external=external,
            paystack=paystack,
        )

    final_status = _recompute_run_status(db, split_run)
    if final_status == "completed":
        notify_user(
            db,
            user=user,
            type="split_completed",
            title="Split completed",
            body=f"Your {cycle} salary split completed successfully.",
        )
    db.commit()
    db.refresh(split_run)
    return split_run


def retry_transfer(
    db: Session,
    *,
    transfer: Transfer,
    user: User,
    paystack: PaystackClient,
) -> Transfer:
    """Retry a failed or pending transfer using Paystack's reference idempotency."""
    if user.kyc_status != "verified":
        raise SplitExecutionError(
            "Complete identity verification before retrying transfers", 403
        )
    if transfer.status not in ("failed", "pending"):
        raise SplitExecutionError(
            f"Only failed or pending transfers can be retried (current status: {transfer.status})",
            409,
        )

    split_run = db.get(SplitRun, transfer.split_run_id)
    if split_run is None or split_run.user_id != user.id:
        raise SplitExecutionError("Transfer not found", 404)

    collection = db.scalar(
        select(Account).where(Account.user_id == user.id, Account.type == "collection")
    )
    if collection is None:
        raise SplitExecutionError("Collection account not found", 404)

    if (
        transfer.status == "failed"
        and get_balance(db, collection.id) < transfer.amount_kobo
    ):
        raise SplitExecutionError(
            "Insufficient collection balance to retry transfer", 422
        )

    external = get_external_account(db)
    _dispatch_transfer(
        db,
        transfer=transfer,
        split_run=split_run,
        user=user,
        collection=collection,
        external=external,
        paystack=paystack,
    )
    final_status = _recompute_run_status(db, split_run)
    if final_status == "completed":
        notify_user(
            db,
            user=user,
            type="split_completed",
            title="Split completed",
            body=f"Your {split_run.cycle_key} salary split completed successfully.",
        )
    db.commit()
    db.refresh(transfer)
    return transfer


def process_transfer_event(
    db: Session,
    event: str,
    data: dict,
    paystack: PaystackClient,
) -> str:
    """Safely reconcile Paystack transfer webhooks against the local ledger.

    The transfer row is locked while processing so simultaneous webhook deliveries
    cannot both create ledger movements for the same transfer.
    """
    reference = str(data.get("reference") or "")
    transfer_id = _parse_transfer_id(reference)

    transfer = None
    if transfer_id is not None:
        transfer = db.scalar(
            select(Transfer).where(Transfer.id == transfer_id).with_for_update()
        )

    if transfer is None and data.get("transfer_code"):
        transfer = db.scalar(
            select(Transfer)
            .where(Transfer.provider_transfer_code == str(data["transfer_code"]))
            .with_for_update()
        )

    if transfer is None:
        return "ignored"

    split_run = db.get(SplitRun, transfer.split_run_id)
    user = db.get(User, split_run.user_id) if split_run else None
    if split_run is None or user is None:
        return "ignored"

    # The UUID portion must identify this transfer. Paystack transfer_code is also
    # checked when we have already stored one, which helps reject stale attempts.
    if reference and _parse_transfer_id(reference) != transfer.id:
        return "stale"

    incoming_transfer_code = data.get("transfer_code")
    if (
        incoming_transfer_code
        and transfer.provider_transfer_code
        and str(incoming_transfer_code) != str(transfer.provider_transfer_code)
    ):
        return "stale"

    if not _webhook_details_match(transfer, data):
        return _flag_reconciliation(
            db,
            user=user,
            transfer=transfer,
            message=(
                "Transfer webhook amount or currency did not match the recorded transfer. "
                "Manual reconciliation required."
            ),
        )

    if event == "transfer.success":
        if transfer.status == "success":
            return "duplicate"

        was_previously_failed = transfer.status == "failed"
        if was_previously_failed:
            # A failure may have been processed before a later success notification.
            # Verify directly with Paystack before recording a second debit.
            if not reference:
                return _flag_reconciliation(
                    db,
                    user=user,
                    transfer=transfer,
                    message="Conflicting success event did not include a transfer reference.",
                )

            verified = paystack.verify_transfer(reference)
            if not _verified_transfer_matches(transfer, reference, verified):
                return _flag_reconciliation(
                    db,
                    user=user,
                    transfer=transfer,
                    message="Paystack verification did not match the recorded transfer.",
                )

            if str(verified.get("status") or "").lower() != "success":
                return _flag_reconciliation(
                    db,
                    user=user,
                    transfer=transfer,
                    message=(
                        "Paystack verification did not confirm success. "
                        "Manual reconciliation required."
                    ),
                )

            collection = db.scalar(
                select(Account).where(
                    Account.user_id == user.id,
                    Account.type == "collection",
                )
            )
            if collection is None:
                return _flag_reconciliation(
                    db,
                    user=user,
                    transfer=transfer,
                    message="Collection account missing during transfer reconciliation.",
                )

            external = get_external_account(db)
            # The earlier failure event returned the reservation. This new, uniquely
            # referenced transaction records the payout now confirmed by Paystack.
            post_transaction(
                db,
                kind="split_transfer_reconciliation",
                reference=f"transfer_reconcile_success:{transfer.id}:{transfer.attempts}",
                entries=[
                    (collection.id, -transfer.amount_kobo),
                    (external.id, transfer.amount_kobo),
                ],
            )

        transfer.status = "success"
        transfer.failure_reason = None
        if incoming_transfer_code:
            transfer.provider_transfer_code = str(incoming_transfer_code)

        final_status = _recompute_run_status(db, split_run)
        if final_status == "completed":
            notify_user(
                db,
                user=user,
                type="split_completed",
                title="Split completed",
                body=f"Your {split_run.cycle_key} salary split completed successfully.",
            )
        return "reconciled" if was_previously_failed else "processed"

    if event in ("transfer.failed", "transfer.reversed"):
        if transfer.status == "failed":
            return "duplicate"

        # A reversal after a success is a new financial event. Either failure
        # flavor arriving after success is checked with Paystack first to
        # avoid reversing a good payout because of a spurious event.
        reversal_after_success = transfer.status == "success"
        if reversal_after_success:
            if not reference:
                return _flag_reconciliation(
                    db,
                    user=user,
                    transfer=transfer,
                    message="Conflicting failure event did not include a transfer reference.",
                )
            verified = paystack.verify_transfer(reference)
            if not _verified_transfer_matches(transfer, reference, verified):
                return _flag_reconciliation(
                    db,
                    user=user,
                    transfer=transfer,
                    message="Paystack verification did not match the recorded transfer.",
                )
            verified_status = str(verified.get("status") or "").lower()
            if verified_status not in ("failed", "reversed"):
                return _flag_reconciliation(
                    db,
                    user=user,
                    transfer=transfer,
                    message="Paystack has not confirmed that the successful transfer failed.",
                )

        collection = db.scalar(
            select(Account).where(
                Account.user_id == user.id, Account.type == "collection"
            )
        )
        if collection is None:
            return _flag_reconciliation(
                db,
                user=user,
                transfer=transfer,
                message="Collection account missing while returning transfer funds.",
            )

        external = get_external_account(db)
        _reverse_transfer_ledger(
            db,
            transfer=transfer,
            collection=collection,
            external=external,
            suffix="after_success" if reversal_after_success else None,
        )
        transfer.status = "failed"
        transfer.failure_reason = str(data.get("reason") or event)
        _recompute_run_status(db, split_run)
        _notify_transfer_failed(
            db,
            user=user,
            transfer=transfer,
            message=transfer.failure_reason,
        )
        return "processed"

    return "ignored"
