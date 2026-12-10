from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import (
    accounts,
    beneficiaries,
    cron,
    kyc,
    me,
    notifications,
    split_rules,
    splits,
    transactions,
    webhooks,
)

app = FastAPI(title="PaySplit API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(me.router)
app.include_router(kyc.router)
app.include_router(accounts.router)
app.include_router(beneficiaries.router)
app.include_router(split_rules.router)
app.include_router(splits.router)
app.include_router(transactions.router)
app.include_router(notifications.router)
app.include_router(webhooks.router)
app.include_router(cron.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
