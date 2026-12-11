from datetime import date, datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db import get_db
from app.deps import get_paystack
from app.integrations.paystack import PaystackClient
from app.models import (
    Account,
    Beneficiary,
    LedgerEntry,
    LedgerTransaction,
    SplitRule,
    SplitRuleItem,
    SplitRun,
    Transfer,
    User,
)
from app.services.ledger import get_balance
from app.services.split import RuleItem, SplitError, calculate_split
from app.services.split_execution import (
    SplitExecutionError,
    current_cycle_key,
    execute_split_run,
    retry_transfer,
)

router = APIRouter(tags=["splits"])


class RunSplitRequest(BaseModel):
    cycle_key: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{4,20}$")
    amount_kobo: int | None = Field(default=None, gt=0)


def _serialize_transfer(t: Transfer, ben: Beneficiary | None) -> dict:
    return {
        "id": str(t.id),
        "split_run_id": str(t.split_run_id),
        "rule_item_id": str(t.rule_item_id),
        "beneficiary_id": str(t.beneficiary_id) if t.beneficiary_id else None,
        "beneficiary_name": ben.name if ben else None,
        "account_number": ben.account_number if ben else None,
        "bank_code": ben.bank_code if ben else None,
        "amount_kobo": t.amount_kobo,
        "status": t.status,
        "provider_transfer_code": t.provider_transfer_code,
        "failure_reason": t.failure_reason,
        "attempts": t.attempts,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


def _savings_moves_for_run(db: Session, run_id: UUID) -> list[dict]:
    txns = list(
        db.scalars(
            select(LedgerTransaction).where(
                LedgerTransaction.kind == "savings_move",
                LedgerTransaction.reference.like(f"savings:{run_id}:%"),
            )
        )
    )
    moves = []
    for txn in txns:
        positive_entry = db.scalar(
            select(LedgerEntry).where(
                LedgerEntry.ledger_txn_id == txn.id,
                LedgerEntry.amount_kobo > 0,
            )
        )
        if positive_entry is not None:
            moves.append(
                {
                    "id": str(txn.id),
                    "reference": txn.reference,
                    "amount_kobo": positive_entry.amount_kobo,
                    "created_at": txn.created_at.isoformat() if txn.created_at else None,
                }
            )
    return moves


def _serialize_run(db: Session, run: SplitRun, *, include_details: bool = False) -> dict:
    rule = db.get(SplitRule, run.rule_id)
    transfers = list(
        db.scalars(
            select(Transfer).where(Transfer.split_run_id == run.id).order_by(Transfer.created_at)
        )
    )
    savings_moves = _savings_moves_for_run(db, run.id)
    total_allocated = sum(t.amount_kobo for t in transfers) + sum(
        m["amount_kobo"] for m in savings_moves
    )
    payload = {
        "id": str(run.id),
        "rule_id": str(run.rule_id),
        "rule_name": rule.name if rule else None,
        "payin_id": str(run.payin_id) if run.payin_id else None,
        "cycle_key": run.cycle_key,
        "trigger": run.trigger,
        "status": run.status,
        "input_kobo": run.input_kobo,
        "total_allocated_kobo": total_allocated,
        "unallocated_kobo": max(run.input_kobo - total_allocated, 0),
        "transfer_count": len(transfers),
        "failed_transfer_count": sum(1 for t in transfers if t.status == "failed"),
        "created_at": run.created_at.isoformat() if run.created_at else None,
    }
    if include_details:
        ben_ids = {t.beneficiary_id for t in transfers if t.beneficiary_id is not None}
        bens = (
            {b.id: b for b in db.scalars(select(Beneficiary).where(Beneficiary.id.in_(ben_ids)))}
            if ben_ids
            else {}
        )
        payload["transfers"] = [
            _serialize_transfer(t, bens.get(t.beneficiary_id) if t.beneficiary_id else None)
            for t in transfers
        ]
        payload["savings_moves"] = savings_moves
    return payload


def _next_cycle_date(today: date, cycle_day: int, already_ran_current: bool) -> date:
    if not already_ran_current:
        # The current cycle has not run yet: the cron job executes it as soon as
        # the cycle day is reached, so the next run is this month's cycle day —
        # or today, when that day has already passed.
        if today.day <= cycle_day:
            return date(today.year, today.month, cycle_day)
        return today
    if today.month == 12:
        return date(today.year + 1, 1, cycle_day)
    return date(today.year, today.month + 1, cycle_day)


@router.get("/splits/upcoming")
def upcoming_split(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    today = datetime.now(timezone.utc).date()
    this_cycle = current_cycle_key()
    already_ran = (
        db.scalar(
            select(SplitRun.id).where(
                SplitRun.user_id == user.id,
                SplitRun.cycle_key == this_cycle,
            )
        )
        is not None
    )
    collection = db.scalar(
        select(Account).where(Account.user_id == user.id, Account.type == "collection")
    )
    balance_kobo = get_balance(db, collection.id) if collection else 0
    rule = db.scalar(
        select(SplitRule).where(SplitRule.user_id == user.id, SplitRule.active.is_(True))
    )
    if rule is None:
        return {
            "has_active_rule": False,
            "kyc_verified": user.kyc_status == "verified",
            "collection_balance_kobo": balance_kobo,
            "already_ran_this_cycle": already_ran,
            "next_run_date": None,
            "cycle_key": this_cycle,
            "estimated_allocations": [],
            "estimated_unallocated_kobo": balance_kobo,
            "warning": "No active split rule configured.",
        }

    next_date = _next_cycle_date(today, rule.cycle_day, already_ran)
    target_cycle = next_date.strftime("%Y-%m")
    items = list(
        db.scalars(
            select(SplitRuleItem)
            .where(SplitRuleItem.rule_id == rule.id)
            .order_by(SplitRuleItem.position)
        )
    )
    ben_ids = {i.beneficiary_id for i in items if i.beneficiary_id is not None}
    bens = (
        {b.id: b for b in db.scalars(select(Beneficiary).where(Beneficiary.id.in_(ben_ids)))}
        if ben_ids
        else {}
    )
    item_by_id = {str(i.id): i for i in items}

    estimated_allocations = []
    estimated_unallocated = balance_kobo
    warning = None
    if user.kyc_status != "verified":
        warning = "Complete identity verification before disbursements can run."
    elif balance_kobo <= 0:
        warning = "Fund your collection account to run your next split."
    elif items:
        try:
            res = calculate_split(
                balance_kobo,
                [
                    RuleItem(
                        id=str(i.id),
                        position=i.position,
                        kind=i.kind,
                        amount_kobo=i.amount_kobo,
                        basis_points=i.basis_points,
                    )
                    for i in items
                ],
            )
            estimated_unallocated = res.unallocated_kobo
            for a in res.allocations:
                it = item_by_id[a.item_id]
                ben = bens.get(it.beneficiary_id) if it.beneficiary_id else None
                estimated_allocations.append(
                    {
                        "item_id": a.item_id,
                        "destination": it.destination,
                        "beneficiary_id": str(it.beneficiary_id) if it.beneficiary_id else None,
                        "beneficiary_name": ben.name if ben else None,
                        "amount_kobo": a.amount_kobo,
                    }
                )
        except SplitError as exc:
            warning = str(exc)

    return {
        "has_active_rule": True,
        "rule_id": str(rule.id),
        "rule_name": rule.name,
        "cycle_day": rule.cycle_day,
        "kyc_verified": user.kyc_status == "verified",
        "collection_balance_kobo": balance_kobo,
        "already_ran_this_cycle": already_ran,
        "next_run_date": next_date.isoformat(),
        "cycle_key": target_cycle,
        "estimated_allocations": estimated_allocations,
        "estimated_unallocated_kobo": estimated_unallocated,
        "warning": warning,
    }


@router.get("/splits/runs")
def list_split_runs(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    runs = list(
        db.scalars(
            select(SplitRun)
            .where(SplitRun.user_id == user.id)
            .order_by(SplitRun.created_at.desc())
        )
    )
    return {"runs": [_serialize_run(db, r) for r in runs]}


@router.get("/splits/runs/{run_id}")
def get_split_run(
    run_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    run = db.scalar(select(SplitRun).where(SplitRun.id == run_id, SplitRun.user_id == user.id))
    if run is None:
        raise HTTPException(404, "Split run not found")
    return _serialize_run(db, run, include_details=True)


@router.post("/splits/run")
def run_split_manually(
    body: RunSplitRequest | None = Body(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    paystack: PaystackClient = Depends(get_paystack),
) -> dict:
    try:
        run = execute_split_run(
            db,
            user=user,
            paystack=paystack,
            trigger="manual",
            cycle_key=body.cycle_key if body else None,
            input_kobo=body.amount_kobo if body else None,
        )
    except SplitExecutionError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    return _serialize_run(db, run, include_details=True)


@router.post("/transfers/{transfer_id}/retry")
def retry_failed_transfer(
    transfer_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    paystack: PaystackClient = Depends(get_paystack),
) -> dict:
    transfer = db.get(Transfer, transfer_id)
    if transfer is None:
        raise HTTPException(404, "Transfer not found")
    run = db.get(SplitRun, transfer.split_run_id)
    if run is None or run.user_id != user.id:
        raise HTTPException(404, "Transfer not found")
    try:
        updated = retry_transfer(db, transfer=transfer, user=user, paystack=paystack)
    except SplitExecutionError as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    ben = db.get(Beneficiary, updated.beneficiary_id) if updated.beneficiary_id else None
    return _serialize_transfer(updated, ben)
