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
