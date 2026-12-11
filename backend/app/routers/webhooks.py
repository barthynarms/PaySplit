import hashlib
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.deps import get_paystack
from app.integrations.paystack import PaystackClient, PaystackError
from app.models import WebhookEvent
from app.services.payins import process_charge_success
from app.services.split_execution import process_transfer_event
from app.services.webhook_signature import verify_legacy_signature, verify_signed_header

router = APIRouter(tags=["webhooks"])


async def raw_body(request: Request) -> bytes:
    return await request.body()


def _signature_ok(
    raw: bytes, new_header: str | None, legacy_header: str | None
) -> bool:
    if new_header and settings.paystack_webhook_secret:
        if verify_signed_header(raw, new_header, [settings.paystack_webhook_secret]):
            return True
    if legacy_header and settings.paystack_secret_key:
        return verify_legacy_signature(raw, legacy_header, settings.paystack_secret_key)
    return False


def _event_ref(event: str, data: dict, raw: bytes) -> str:
    identifier = data.get("id") or data.get("reference") or data.get("transfer_code")
    if identifier:
        return f"{event}:{identifier}"[:150]
    return f"{event}:sha256:{hashlib.sha256(raw).hexdigest()}"[:150]


@router.post("/webhooks/paystack")
def paystack_webhook(
    raw: bytes = Depends(raw_body),
    paystack_signature: str | None = Header(default=None),
    x_paystack_signature: str | None = Header(default=None),
    db: Session = Depends(get_db),
    paystack: PaystackClient = Depends(get_paystack),
) -> dict:
    # 1. Authenticate: nothing is stored or processed unless the signature is valid.
    if not _signature_ok(raw, paystack_signature, x_paystack_signature):
        raise HTTPException(401, "Invalid signature")

    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "Invalid JSON") from None
    event, data = payload.get("event"), payload.get("data")
    if not isinstance(event, str) or not isinstance(data, dict):
        raise HTTPException(400, "Malformed event")

    # 2. Store first, so a replay is harmless and nothing is lost if processing fails.
    ref = _event_ref(event, data, raw)
    row = db.scalar(
        select(WebhookEvent).where(
            WebhookEvent.provider == "paystack", WebhookEvent.event_ref == ref
        )
    )
    if row is not None and row.processed_at is not None:
        return {"status": "duplicate"}
    if row is None:
        row = WebhookEvent(provider="paystack", event_ref=ref, payload=payload)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:  # another delivery of the same event is being handled
            db.rollback()
            return {"status": "duplicate"}

    # 3. Process.
    done, outcome = False, "ignored"
    try:
        if event == "charge.success":
            outcome = process_charge_success(db, data, paystack)
            done = True
        elif event in ("transfer.success", "transfer.failed", "transfer.reversed"):
            outcome = process_transfer_event(db, event, data, paystack)
            done = True
        if done:
            row.processed_at = datetime.now(timezone.utc)
        db.commit()
    except PaystackError:
        db.rollback()
        raise HTTPException(503, "Temporary error, please retry") from None
    return {"status": outcome}
