from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db import get_db
from app.deps import get_paystack
from app.integrations.paystack import PaystackClient, PaystackError
from app.models import Beneficiary, SplitRule, SplitRuleItem, User

router = APIRouter(tags=["beneficiaries"])


class ResolveAccountRequest(BaseModel):
    bank_code: str = Field(min_length=1, max_length=20)
    account_number: str = Field(pattern=r"^\d{10}$")


class CreateBeneficiaryRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    bank_code: str = Field(min_length=1, max_length=20)
    account_number: str = Field(pattern=r"^\d{10}$")
    account_name: str | None = Field(default=None, max_length=200)


def _view(b: Beneficiary) -> dict:
    return {
        "id": str(b.id),
        "name": b.name,
        "bank_code": b.bank_code,
        "account_number": b.account_number,
        "account_name": b.account_name,
        "paystack_recipient_code": b.paystack_recipient_code,
    }


def _raise_paystack(exc: PaystackError) -> None:
    if exc.status_code is not None and 400 <= exc.status_code < 500:
        raise HTTPException(422, str(exc)) from None
    raise HTTPException(502, "Payment provider error. Please try again.") from None


@router.get("/banks")
def list_banks(
    _: User = Depends(get_current_user),
    paystack: PaystackClient = Depends(get_paystack),
) -> dict:
    try:
        banks = paystack.list_banks()
    except PaystackError as exc:
        _raise_paystack(exc)
    cleaned = [
        {"name": b.get("name"), "code": b.get("code")}
        for b in banks
        if b.get("name") and b.get("code") and b.get("active", True) is not False
    ]
    cleaned.sort(key=lambda b: str(b["name"]).lower())
    return {"banks": cleaned}


@router.post("/banks/resolve")
def resolve_bank_account(
    body: ResolveAccountRequest,
    _: User = Depends(get_current_user),
    paystack: PaystackClient = Depends(get_paystack),
) -> dict:
    try:
        data = paystack.resolve_account(
            account_number=body.account_number,
            bank_code=body.bank_code,
        )
    except PaystackError as exc:
        _raise_paystack(exc)
    return {
        "account_number": data.get("account_number") or body.account_number,
        "account_name": data.get("account_name"),
        "bank_code": body.bank_code,
    }


@router.get("/beneficiaries")
def list_beneficiaries(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = db.scalars(
        select(Beneficiary)
        .where(Beneficiary.user_id == user.id, Beneficiary.deleted_at.is_(None))
        .order_by(Beneficiary.name)
    )
    return {"beneficiaries": [_view(b) for b in rows]}


@router.post("/beneficiaries", status_code=201)
def create_beneficiary(
    body: CreateBeneficiaryRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    paystack: PaystackClient = Depends(get_paystack),
) -> dict:
    existing = db.scalar(
        select(Beneficiary).where(
            Beneficiary.user_id == user.id,
            Beneficiary.bank_code == body.bank_code,
            Beneficiary.account_number == body.account_number,
            Beneficiary.deleted_at.is_(None),
        )
    )
    if existing is not None:
        raise HTTPException(409, "A beneficiary with this bank account already exists")

    resolved_name = body.account_name.strip() if body.account_name else None
    try:
        if not resolved_name:
            resolved = paystack.resolve_account(
                account_number=body.account_number,
                bank_code=body.bank_code,
            )
            resolved_name = resolved.get("account_name") or body.name.strip()
        recipient_code = paystack.create_transfer_recipient(
            name=resolved_name,
            account_number=body.account_number,
            bank_code=body.bank_code,
        )
    except PaystackError as exc:
        _raise_paystack(exc)

    row = Beneficiary(
        user_id=user.id,
        name=body.name.strip(),
        bank_code=body.bank_code,
        account_number=body.account_number,
        account_name=resolved_name,
        paystack_recipient_code=recipient_code,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _view(row)


@router.delete("/beneficiaries/{beneficiary_id}")
def delete_beneficiary(
    beneficiary_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    row = db.scalar(
        select(Beneficiary).where(
            Beneficiary.id == beneficiary_id,
            Beneficiary.user_id == user.id,
            Beneficiary.deleted_at.is_(None),
        )
    )
    if row is None:
        raise HTTPException(404, "Beneficiary not found")

    in_active_rule = db.scalar(
        select(SplitRuleItem.id)
        .join(SplitRule, SplitRuleItem.rule_id == SplitRule.id)
        .where(
            SplitRule.user_id == user.id,
            SplitRule.active.is_(True),
            SplitRuleItem.beneficiary_id == row.id,
        )
    )
    if in_active_rule is not None:
        raise HTTPException(409, "Remove this beneficiary from active split rules before deleting")

    row.deleted_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "deleted", "id": str(row.id)}
