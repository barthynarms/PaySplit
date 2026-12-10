from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import settings
from app.db import get_db
from app.deps import get_paystack
from app.integrations.paystack import PaystackClient, PaystackError
from app.models import Account, User
from app.services.ledger import get_balance

router = APIRouter(tags=["accounts"])


class SetupRequest(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    phone: str = Field(pattern=r"^\+?\d{10,15}$")


def _view(account: Account, db: Session) -> dict:
    return {
        "type": account.type,
        "account_number": account.account_number,
        "bank_name": account.bank_name,
        "balance_kobo": get_balance(db, account.id),
    }


def _user_accounts(db: Session, user: User) -> list[Account]:
    return list(db.scalars(select(Account).where(Account.user_id == user.id).order_by(Account.type)))


@router.post("/accounts/setup")
def setup_accounts(
    body: SetupRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    paystack: PaystackClient = Depends(get_paystack),
) -> dict:
    """Create the user's Paystack collection account and internal savings account."""
    if user.kyc_status != "verified":
        raise HTTPException(403, "Complete identity verification first")

    existing = {a.type: a for a in _user_accounts(db, user)}
    if "collection" in existing and existing["collection"].account_number:
        return {"accounts": [_view(a, db) for a in _user_accounts(db, user)]}

    try:
        customer_code = paystack.get_or_create_customer(
            email=user.email, first_name=body.first_name, last_name=body.last_name, phone=body.phone
        )
        dva = paystack.create_dedicated_account(
            customer_code=customer_code, preferred_bank=settings.paystack_preferred_bank
        )
    except PaystackError:
        raise HTTPException(502, "Payment provider error. Please try again.") from None
    account_number = dva.get("account_number")
    if not account_number:
        raise HTTPException(502, "Your account number is still being assigned. Please retry shortly.")

    db.add(
        Account(
            user_id=user.id,
            type="collection",
            provider_ref=customer_code,
            account_number=str(account_number),
            bank_name=(dva.get("bank") or {}).get("name"),
        )
    )
    if "savings" not in existing:
        db.add(Account(user_id=user.id, type="savings"))
    try:
        db.commit()
    except IntegrityError:  # a double-click created them first
        db.rollback()
    return {"accounts": [_view(a, db) for a in _user_accounts(db, user)]}


@router.get("/accounts")
def list_accounts(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return {"accounts": [_view(a, db) for a in _user_accounts(db, user)]}
