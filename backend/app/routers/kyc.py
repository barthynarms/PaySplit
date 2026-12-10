import base64
import binascii
import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import settings
from app.db import get_db
from app.deps import get_dojah
from app.integrations.dojah import DojahClient, DojahError
from app.models import KycRecord, Notification, User

router = APIRouter(tags=["kyc"])
_DATA_URI = re.compile(r"^data:image/[a-zA-Z0-9.+-]+;base64,")


class KycRequest(BaseModel):
    id_type: Literal["NIN", "BVN"]
    id_number: str = Field(pattern=r"^\d{11}$")
    selfie_image: str = Field(min_length=100, max_length=7_000_000)

    @field_validator("selfie_image")
    @classmethod
    def strip_prefix_and_check_base64(cls, value: str) -> str:
        value = _DATA_URI.sub("", value.strip())
        try:
            base64.b64decode(value, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("selfie_image must be valid base64") from None
        return value


@router.post("/kyc/verify")
def verify_kyc(
    body: KycRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    dojah: DojahClient = Depends(get_dojah),
) -> dict:
    if user.kyc_status == "verified":
        raise HTTPException(409, "KYC is already verified")

    since = datetime.now(timezone.utc) - timedelta(days=1)
    attempts = db.scalar(
        select(func.count())
        .select_from(KycRecord)
        .where(KycRecord.user_id == user.id, KycRecord.created_at >= since)
    )
    if attempts >= settings.kyc_max_attempts_per_day:
        raise HTTPException(429, "Too many verification attempts today. Try again tomorrow.")

    # Keep only the last 4 digits of the ID number. Never store the full NIN/BVN or the selfie.
    record = KycRecord(user_id=user.id, id_type=body.id_type, id_last4=body.id_number[-4:], status="pending")
    user.kyc_status = "pending"
    db.add(record)
    db.commit()

    liveness_passed = False
    face_match: bool | None = None
    try:
        live = dojah.check_liveness(body.selfie_image)
        liveness_passed = live.passed
        if live.passed:
            face_match = dojah.verify_selfie(body.id_type, body.id_number, body.selfie_image).match
    except DojahError as exc:
        if exc.status_code not in (400, 404, 422):
            record.status = "error"
            user.kyc_status = "none"
            db.commit()
            raise HTTPException(502, "Verification service is unavailable. Please try again.") from None
        # 400/404/422 means Dojah rejected the details (wrong number or bad image): count as failed.

    verified = liveness_passed and face_match is True
    record.liveness_passed = liveness_passed
    record.status = "verified" if verified else "failed"
    user.kyc_status = record.status
    db.add(
        Notification(
            user_id=user.id,
            type="kyc_" + record.status,
            title="Identity verified" if verified else "Identity verification failed",
            body="You can now set up your PaySplit account."
            if verified
            else "We could not verify your identity. Check your details and try again.",
        )
    )
    db.commit()
    return {"status": record.status, "liveness_passed": liveness_passed, "face_match": face_match}
