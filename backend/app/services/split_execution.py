"""Split execution, Paystack transfer dispatch, retries, and transfer webhook reconciliation."""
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
    return f"transfer:{transfer.id}" if attempt <= 1 else f"transfer:{transfer.id}:{attempt}"


def _reversal_ref(transfer: Transfer, attempt: int) -> str:
    return f"transfer_rev:{transfer.id}:{max(attempt, 1)}"


def _paystack_transfer_ref(transfer: Transfer, attempt: int, *, was_failed: bool) -> str:
    if not was_failed or attempt <= 1:
        return str(transfer.id)
    return f"{transfer.id}-r{attempt}"


def _parse_transfer_id(reference: str | None) -> UUID | None:
    if not reference:
        return None
    raw_id = reference.split("-r", 1)[0]
    try:
        return UUID(raw_id)
    except ValueError:
        return None


def _reverse_transfer_ledger(
    db: Session,
    *,
    transfer: Transfer,
    collection: Account,
    external: Account,
) -> None:
    post_transaction(
        db,
        kind="split_transfer_reversal",
        reference=_reversal_ref(transfer, transfer.attempts),
        entries=[(collection.id, transfer.amount_kobo), (external.id, -transfer.amount_kobo)],
    )


def _recompute_run_status(db: Session, split_run: SplitRun) -> str:
    transfers = list(db.scalars(select(Transfer).where(Transfer.split_run_id == split_run.id)))
    if not transfers:
        split_run.status = "completed"
        return split_run.status
    statuses = {t.status for t in transfers}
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
    beneficiary = db.get(Beneficiary, transfer.beneficiary_id) if transfer.beneficiary_id else None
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
        else:
            transfer.failure_reason = str(exc)
        db.commit()
        return

    # Reserve funds before calling Paystack so concurrent runs cannot double-spend.
    if transfer.attempts == 0 or was_failed:
        post_transaction(
            db,
            kind="split_transfer",
            reference=_debit_ref(transfer, next_attempt),
            entries=[(collection.id, -transfer.amount_kobo), (external.id, transfer.amount_kobo)],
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
            _reverse_transfer_ledger(db, transfer=transfer, collection=collection, external=external)
            notify_user(
                db,
                user=user,
                type="transfer_failed",
                title="Transfer failed",
                body=f"Transfer to {beneficiary.name} failed: {transfer.failure_reason}",
            )
        else:
            # Ambiguous network/5xx failure: keep status 'pending' and keep ledger debit
            # so a retry reuses the same Paystack reference idempotently.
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
        _reverse_transfer_ledger(db, transfer=transfer, collection=collection, external=external)
        notify_user(
            db,
            user=user,
            type="transfer_failed",
            title="Transfer failed",
            body=f"Transfer to {beneficiary.name} failed: {transfer.failure_reason}",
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
        raise SplitExecutionError("Complete identity verification before disbursing funds", 403)

    accounts = {
        a.type: a
        for a in db.scalars(select(Account).where(Account.user_id == user.id))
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
        select(SplitRule).where(SplitRule.user_id == user.id, SplitRule.active.is_(True))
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
        raise SplitExecutionError("Insufficient collection account balance for split", 422)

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
    if (
        db.scalar(
            select(SplitRun.id).where(SplitRun.user_id == user.id, SplitRun.cycle_key == cycle)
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
        raise SplitExecutionError(f"Split already executed for cycle {cycle}", 409) from None

    item_by_id = {str(item.id): item for item in items}
    transfers: list[Transfer] = []
    for alloc in split_result.allocations:
        item = item_by_id[alloc.item_id]
        if item.destination == "savings":
            post_transaction(
                db,
                kind="savings_move",
                reference=f"savings:{split_run.id}:{item.id}",
                entries=[(collection.id, -alloc.amount_kobo), (savings.id, alloc.amount_kobo)],
            )
        else:
            transfer = Transfer(
                split_run_id=split_run.id,
                rule_item_id=item.id,
                beneficiary_id=item.beneficiary_id,
                amount_kobo=alloc.amount_kobo,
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
    """Safely retry a failed or pending transfer without ever paying twice."""
    if user.kyc_status != "verified":
        raise SplitExecutionError("Complete identity verification before retrying transfers", 403)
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

    if transfer.status == "failed" and get_balance(db, collection.id) < transfer.amount_kobo:
        raise SplitExecutionError("Insufficient collection balance to retry transfer", 422)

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


def process_transfer_event(db: Session, event: str, data: dict) -> str:
    """Reconcile Paystack transfer.success / transfer.failed / transfer.reversed webhooks."""
    transfer = None
    tid = _parse_transfer_id(data.get("reference"))
    if tid is not None:
        transfer = db.get(Transfer, tid)
    if transfer is None and data.get("transfer_code"):
        transfer = db.scalar(
            select(Transfer).where(Transfer.provider_transfer_code == str(data["transfer_code"]))
        )
    if transfer is None:
        return "ignored"

    split_run = db.get(SplitRun, transfer.split_run_id)
    user = db.get(User, split_run.user_id) if split_run else None
    if split_run is None or user is None:
        return "ignored"

    if event == "transfer.success":
        if transfer.status == "success":
            return "duplicate"
        transfer.status = "success"
        transfer.failure_reason = None
        if data.get("transfer_code"):
            transfer.provider_transfer_code = str(data["transfer_code"])
        final_status = _recompute_run_status(db, split_run)
        if final_status == "completed":
            notify_user(
                db,
                user=user,
                type="split_completed",
                title="Split completed",
                body=f"Your {split_run.cycle_key} salary split completed successfully.",
            )
        return "processed"

    if event in ("transfer.failed", "transfer.reversed"):
        if transfer.status == "failed":
            return "duplicate"
        transfer.status = "failed"
        transfer.failure_reason = str(data.get("reason") or event)
        collection = db.scalar(
            select(Account).where(Account.user_id == user.id, Account.type == "collection")
        )
        if collection is not None:
            external = get_external_account(db)
            _reverse_transfer_ledger(db, transfer=transfer, collection=collection, external=external)
        _recompute_run_status(db, split_run)
        beneficiary = db.get(Beneficiary, transfer.beneficiary_id) if transfer.beneficiary_id else None
        target = beneficiary.name if beneficiary else "beneficiary"
        notify_user(
            db,
            user=user,
            type="transfer_failed",
            title="Transfer failed",
            body=f"Transfer to {target} failed ({transfer.failure_reason}). Funds were returned to your collection account.",
        )
        return "processed"

    return "ignored"
