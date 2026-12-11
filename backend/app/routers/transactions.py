import csv
import html
import io
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db import get_db
from app.models import (
    Account,
    Beneficiary,
    LedgerEntry,
    LedgerTransaction,
    Payin,
    SplitRun,
    Transfer,
    User,
)
from app.services.ledger import get_balance
from app.services.payins import format_naira

router = APIRouter(tags=["transactions"])


def _safe_csv_cell(value: object) -> str:
    text = str(value or "")
    if text and text[0] in ("=", "+", "-", "@"):
        return "'" + text
    return text


def _as_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _collect_user_transactions(db: Session, user: User) -> list[dict]:
    items: list[dict] = []

    accounts = {
        a.id: a
        for a in db.scalars(select(Account).where(Account.user_id == user.id))
    }

    for payin in db.scalars(select(Payin).where(Payin.user_id == user.id)):
        acc = accounts.get(payin.account_id)
        dt = _as_utc(payin.received_at)
        items.append(
            {
                "id": str(payin.id),
                "type": "payin",
                "direction": "credit",
                "amount_kobo": payin.amount_kobo,
                "status": "completed",
                "reference": payin.provider_reference,
                "title": "Salary Pay-in",
                "counterparty": f"{acc.bank_name or 'Virtual Account'} ({acc.account_number})"
                if acc and acc.account_number
                else "Collection Account",
                "split_run_id": None,
                "failure_reason": None,
                "created_at": dt.isoformat(),
                "_dt": dt,
            }
        )

    runs = {
        r.id: r
        for r in db.scalars(select(SplitRun).where(SplitRun.user_id == user.id))
    }
    if runs:
        run_ids = list(runs.keys())
        transfers = list(db.scalars(select(Transfer).where(Transfer.split_run_id.in_(run_ids))))
        ben_ids = {t.beneficiary_id for t in transfers if t.beneficiary_id is not None}
        bens = (
            {b.id: b for b in db.scalars(select(Beneficiary).where(Beneficiary.id.in_(ben_ids)))}
            if ben_ids
            else {}
        )
        for tr in transfers:
            ben = bens.get(tr.beneficiary_id) if tr.beneficiary_id else None
            dt = _as_utc(tr.created_at)
            items.append(
                {
                    "id": str(tr.id),
                    "type": "transfer",
                    "direction": "debit",
                    "amount_kobo": tr.amount_kobo,
                    "status": tr.status,
                    "reference": tr.provider_transfer_code or str(tr.id),
                    "title": f"Transfer to {ben.name}" if ben else "Beneficiary Transfer",
                    "counterparty": f"{ben.account_number} (Bank {ben.bank_code})" if ben else "Beneficiary",
                    "split_run_id": str(tr.split_run_id),
                    "failure_reason": tr.failure_reason,
                    "created_at": dt.isoformat(),
                    "_dt": dt,
                }
            )

        savings_account = next((a for a in accounts.values() if a.type == "savings"), None)
        if savings_account is not None:
            savings_rows = db.execute(
                select(LedgerTransaction, LedgerEntry)
                .join(LedgerEntry, LedgerEntry.ledger_txn_id == LedgerTransaction.id)
                .where(
                    LedgerTransaction.kind == "savings_move",
                    LedgerEntry.account_id == savings_account.id,
                    LedgerEntry.amount_kobo > 0,
                )
            ).all()
            for txn, entry in savings_rows:
                parts = txn.reference.split(":")
                run_id_str = parts[1] if len(parts) >= 2 else None
                dt = _as_utc(txn.created_at)
                items.append(
                    {
                        "id": str(txn.id),
                        "type": "savings_move",
                        "direction": "internal",
                        "amount_kobo": entry.amount_kobo,
                        "status": "completed",
                        "reference": txn.reference,
                        "title": "Transfer to Savings Wallet",
                        "counterparty": "PaySplit Savings",
                        "split_run_id": run_id_str,
                        "failure_reason": None,
                        "created_at": dt.isoformat(),
                        "_dt": dt,
                    }
                )

    items.sort(key=lambda item: item["_dt"], reverse=True)
    return items


def _strip_internal(item: dict) -> dict:
    return {k: v for k, v in item.items() if k != "_dt"}


def _filter_items(
    items: list[dict],
    *,
    txn_type: str | None = None,
    status: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> list[dict]:
    out = []
    for item in items:
        if txn_type and item["type"] != txn_type:
            continue
        if status and item["status"] != status:
            continue
        item_date = item["_dt"].date()
        if from_date and item_date < from_date:
            continue
        if to_date and item_date > to_date:
            continue
        out.append(item)
    return out


def _get_transaction_detail(db: Session, user: User, txn_type: str, txn_id: UUID) -> dict:
    items = _collect_user_transactions(db, user)
    target = next(
        (i for i in items if i["type"] == txn_type and i["id"] == str(txn_id)),
        None,
    )
    if target is None:
        raise HTTPException(404, "Transaction not found")

    detail = _strip_internal(target)
    detail["user_email"] = user.email
    detail["user_name"] = user.full_name or user.email
    detail["amount_formatted"] = format_naira(detail["amount_kobo"])

    ledger_ref = None
    if txn_type == "payin":
        ledger_ref = f"payin:{detail['reference']}"
    elif txn_type == "savings_move":
        ledger_ref = detail["reference"]
    elif txn_type == "transfer":
        ledger_ref = f"transfer:{txn_id}"

    entries = []
    if txn_type == "transfer":
        txns = list(
            db.scalars(
                select(LedgerTransaction)
                .where(
                    or_(
                        LedgerTransaction.reference == f"transfer:{txn_id}",
                        LedgerTransaction.reference.like(f"transfer:{txn_id}:%"),
                        LedgerTransaction.reference.like(f"transfer_rev:{txn_id}:%"),
                        LedgerTransaction.reference.like(
                            f"transfer_reconcile_success:{txn_id}:%"
                        ),
                    )
                )
                .order_by(LedgerTransaction.created_at)
            )
        )
    elif ledger_ref:
        txns = list(db.scalars(select(LedgerTransaction).where(LedgerTransaction.reference == ledger_ref)))
    else:
        txns = []

    for txn in txns:
        for e in db.scalars(select(LedgerEntry).where(LedgerEntry.ledger_txn_id == txn.id)):
            acc = db.get(Account, e.account_id)
            entries.append(
                {
                    "kind": txn.kind,
                    "reference": txn.reference,
                    "account_type": acc.type if acc else "unknown",
                    "amount_kobo": e.amount_kobo,
                }
            )
    detail["ledger_entries"] = entries
    return detail


@router.get("/transactions")
def list_transactions(
    type: Literal["payin", "savings_move", "transfer"] | None = None,
    status: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    items = _filter_items(
        _collect_user_transactions(db, user),
        txn_type=type,
        status=status,
        from_date=from_date,
        to_date=to_date,
    )
    page = items[offset : offset + limit]
    return {
        "transactions": [_strip_internal(i) for i in page],
        "total": len(items),
    }


@router.get("/transactions/{txn_type}/{txn_id}")
def get_transaction(
    txn_type: Literal["payin", "savings_move", "transfer"],
    txn_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return _get_transaction_detail(db, user, txn_type, txn_id)


@router.get("/transactions/{txn_type}/{txn_id}/receipt")
def get_transaction_receipt(
    txn_type: Literal["payin", "savings_move", "transfer"],
    txn_id: UUID,
    format: Literal["json", "html", "txt"] = "json",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    detail = _get_transaction_detail(db, user, txn_type, txn_id)
    if format == "json":
        return {"receipt": detail}

    if format == "txt":
        lines = [
            "PAYSPLIT TRANSACTION RECEIPT",
            f"Reference: {detail['reference']}",
            f"Type: {detail['type']}",
            f"Title: {detail['title']}",
            f"Account Holder: {detail['user_name']}",
            f"Counterparty: {detail['counterparty']}",
            f"Amount: {detail['amount_formatted']}",
            f"Status: {detail['status']}",
            f"Date (UTC): {detail['created_at']}",
        ]
        if detail.get("failure_reason"):
            lines.append(f"Reason: {detail['failure_reason']}")
        return Response(
            content="\n".join(lines) + "\n",
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="paysplit-receipt-{txn_id}.txt"'
            },
        )

    reason_row = (
        f"<tr><th>Reason</th><td>{html.escape(str(detail['failure_reason']))}</td></tr>"
        if detail.get("failure_reason")
        else ""
    )
    body = f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>PaySplit Receipt</title>
<style>body{{font-family:Arial,sans-serif;max-width:600px;margin:40px auto;color:#1e2a4a}}
table{{width:100%;border-collapse:collapse}}th,td{{padding:10px;border-bottom:1px solid #e5e7eb;text-align:left}}</style>
</head>
<body>
<h2>PaySplit Transaction Receipt</h2>
<table>
<tr><th>Reference</th><td>{html.escape(str(detail['reference']))}</td></tr>
<tr><th>Title</th><td>{html.escape(str(detail['title']))}</td></tr>
<tr><th>Type</th><td>{html.escape(str(detail['type']))}</td></tr>
<tr><th>Account Holder</th><td>{html.escape(str(detail['user_name']))}</td></tr>
<tr><th>Counterparty</th><td>{html.escape(str(detail['counterparty']))}</td></tr>
<tr><th>Amount</th><td><strong>{html.escape(str(detail['amount_formatted']))}</strong></td></tr>
<tr><th>Status</th><td>{html.escape(str(detail['status']))}</td></tr>
<tr><th>Date (UTC)</th><td>{html.escape(str(detail['created_at']))}</td></tr>
{reason_row}
</table>
</body></html>"""
    return Response(
        content=body,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="paysplit-receipt-{txn_id}.html"'},
    )


def _build_statement(
    db: Session,
    user: User,
    from_date: date | None,
    to_date: date | None,
) -> dict:
    today = datetime.now(timezone.utc).date()
    start = from_date or (today - timedelta(days=30))
    end = to_date or today
    if start > end:
        raise HTTPException(422, "from_date cannot be after to_date")

    accounts = {
        a.type: a for a in db.scalars(select(Account).where(Account.user_id == user.id))
    }
    collection_balance = get_balance(db, accounts["collection"].id) if "collection" in accounts else 0
    savings_balance = get_balance(db, accounts["savings"].id) if "savings" in accounts else 0

    filtered = _filter_items(
        _collect_user_transactions(db, user),
        from_date=start,
        to_date=end,
    )
    total_payins = sum(i["amount_kobo"] for i in filtered if i["type"] == "payin")
    total_transfers = sum(
        i["amount_kobo"]
        for i in filtered
        if i["type"] == "transfer" and i["status"] != "failed"
    )
    total_saved = sum(i["amount_kobo"] for i in filtered if i["type"] == "savings_move")

    return {
        "period": {"from_date": start.isoformat(), "to_date": end.isoformat()},
        "balances": {
            "collection_kobo": collection_balance,
            "savings_kobo": savings_balance,
        },
        "summary": {
            "total_payins_kobo": total_payins,
            "total_transfers_kobo": total_transfers,
            "total_saved_kobo": total_saved,
            "transaction_count": len(filtered),
        },
        "entries": [_strip_internal(i) for i in filtered],
    }


@router.get("/statements")
def get_statement(
    from_date: date | None = None,
    to_date: date | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return _build_statement(db, user, from_date, to_date)


@router.get("/statements/export")
def export_statement_csv(
    from_date: date | None = None,
    to_date: date | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    statement = _build_statement(db, user, from_date, to_date)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Date (UTC)", "Type", "Direction", "Reference", "Title", "Counterparty", "Amount (NGN)", "Status"])
    for row in statement["entries"]:
        naira = f"{row['amount_kobo'] // 100}.{row['amount_kobo'] % 100:02d}"
        writer.writerow(
            [
                _safe_csv_cell(row["created_at"]),
                _safe_csv_cell(row["type"]),
                _safe_csv_cell(row["direction"]),
                _safe_csv_cell(row["reference"]),
                _safe_csv_cell(row["title"]),
                _safe_csv_cell(row["counterparty"]),
                naira,
                _safe_csv_cell(row["status"]),
            ]
        )
    period = statement["period"]
    filename = f"paysplit-statement-{period['from_date']}-to-{period['to_date']}.csv"
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
