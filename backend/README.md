# PaySplit backend (FastAPI)

## Setup
```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then fill in DATABASE_URL and keys
```

## Run tests (no database needed)
```bash
pytest
```

## Create the database tables
```bash
alembic revision --autogenerate -m "initial schema"
alembic upgrade head
```

## Run the API
```bash
uvicorn app.main:app --reload
# open http://127.0.0.1:8000/docs
```

## Money rules
- Amounts are integer kobo. Percentages are basis points (10% = 1000).
- `app/services/split.py` is a pure calculator: totals always add up.
- `app/services/ledger.py` records balanced transactions (entries sum to zero).
- Unique constraints guard double runs and double transfers:
  `split_runs(user_id, cycle_key)` and `transfers(split_run_id, rule_item_id)`.

## Day 2: login, KYC, accounts and the Paystack webhook

Endpoints (all JSON; send `Authorization: Bearer <Supabase access token>`):

| Method | Path | What it does |
|---|---|---|
| GET / PATCH | `/me` | Current user (created locally on first call) & profile update |
| POST | `/kyc/verify` | NIN/BVN + selfie: liveness check, then face match (Dojah) |
| POST | `/accounts/setup` | After KYC: Paystack customer + dedicated account, plus savings wallet |
| GET | `/accounts` | Your accounts and balances (from the ledger) |
| GET | `/banks` | List Nigerian banks (Paystack) |
| POST | `/banks/resolve` | Resolve NUBAN account name (Paystack) |
| GET / POST / DELETE | `/beneficiaries` | Manage payout beneficiaries & Paystack transfer recipients |
| GET / POST / PUT / PATCH / DELETE | `/split-rules` | Manage split rules (`fixed` kobo / `percent` basis points) |
| POST | `/split-rules/preview` | Preview split allocations without executing |
| GET | `/splits/upcoming` | Next scheduled split date and estimated breakdown |
| GET | `/splits/runs`, `/splits/runs/{id}` | Past split executions and transfer status details |
| POST | `/splits/run` | Manually run the active split rule for a pay cycle |
| POST | `/transfers/{id}/retry` | Idempotently retry a failed or pending transfer |
| GET | `/transactions`, `/transactions/{type}/{id}` | Unified activity history and per-transaction ledger detail |
| GET | `/transactions/{type}/{id}/receipt` | Downloadable receipt (`?format=json\|html\|txt`) |
| GET | `/statements`, `/statements/export` | Account statement summary and CSV export |
| GET / POST | `/notifications` | In-app notifications and mark-as-read |
| POST | `/webhooks/paystack` | Paystack `charge.success` & `transfer.*` events (signature-verified, deduplicated) |
| POST | `/cron/run-splits` | Scheduled pay-cycle split runner (protected by `X-Cron-Secret`) |

Safety rules in the code:
- Webhooks are verified against the raw body before anything is stored or processed.
- Every event is stored first; a replay or a different event with the same payment reference never credits twice.
- `charge.success` is re-checked with Paystack's verify endpoint (turn off only for local simulation with `PAYSTACK_VERIFY_CHARGES=false`).
- The full NIN/BVN and the selfie are never stored. Only the last 4 digits are kept.

Simulate a payment locally (needs `PAYSTACK_VERIFY_CHARGES=false` and the server running):
```bash
python -m scripts.simulate_paystack_webhook --account 9930000123 --naira 600000
```
