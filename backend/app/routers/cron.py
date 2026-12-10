import hmac
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.deps import get_paystack
from app.integrations.paystack import PaystackClient
from app.models import SplitRule, SplitRun, User
from app.services.split_execution import (
    SplitExecutionError,
    current_cycle_key,
    execute_split_run,
)

router = APIRouter(tags=["cron"])


@router.post("/cron/run-splits")
def run_due_splits(
    x_cron_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
    paystack: PaystackClient = Depends(get_paystack),
) -> dict:
    if (
        not settings.cron_secret
        or not x_cron_secret
        or not hmac.compare_digest(x_cron_secret, settings.cron_secret)
    ):
        raise HTTPException(401, "Invalid cron secret")

    now = datetime.now(timezone.utc)
    cycle = current_cycle_key(now)
    due_rows = db.execute(
        select(User, SplitRule)
        .join(SplitRule, SplitRule.user_id == User.id)
        .where(
            User.kyc_status == "verified",
            SplitRule.active.is_(True),
            SplitRule.cycle_day <= now.day,
        )
    ).all()

    executed = 0
    skipped = 0
    failed = 0
    for user, _ in due_rows:
        already_ran = (
            db.scalar(
                select(SplitRun.id).where(
                    SplitRun.user_id == user.id,
                    SplitRun.cycle_key == cycle,
                )
            )
            is not None
        )
        if already_ran:
            skipped += 1
            continue
        try:
            run = execute_split_run(
                db,
                user=user,
                paystack=paystack,
                trigger="auto",
                cycle_key=cycle,
            )
            if run.status == "failed":
                failed += 1
            else:
                executed += 1
        except SplitExecutionError:
            skipped += 1

    return {
        "cycle_key": cycle,
        "executed": executed,
        "skipped": skipped,
        "failed": failed,
    }
