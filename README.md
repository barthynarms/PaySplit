# PaySplit

PaySplit is an automated salary routing and savings application. A user receives salary into a dedicated virtual collection account, defines fixed and/or percentage split rules (for beneficiaries and a savings wallet), and PaySplit executes those splits automatically on pay-in or pay cycle while maintaining a zero-sum double-entry ledger.

## Repository Structure

- `backend/` — FastAPI API, SQLAlchemy models, Alembic migrations, Dojah KYC client, Paystack client, double-entry ledger, split calculator, and pytest suite.
- `frontend/` — React + TypeScript + Vite web application (Dashboard, Split Rule Builder, Beneficiaries, History/Receipts/Statements, KYC & Account Setup, Settings, In-App Notifications).
- `backend/vercel.json` & `backend/api/index.py` — Vercel (free Hobby) serverless deployment for the API; `backend/Dockerfile` is the container alternative (runs `alembic upgrade head` on startup).
- `.github/workflows/run-splits.yml` — Scheduled daily cron job calling `POST /cron/run-splits`.
- `TOOL_CHOICES.md` — Detailed rationale for languages, frameworks, sandboxes, and hosting platforms.

---

## Architecture & Core Guarantees

1. **Integer Money & Pure Split Math**
   - All money is stored and computed in integer kobo (`BigInteger`); percentages are stored as basis points (`10% = 1000`).
   - `backend/app/services/split.py` rounds percentage allocations down (`floor`) and leaves any unallocated remainder or rounding dust in the user's `collection` account so `sum(allocations) + unallocated == input_kobo`.
2. **Double-Entry Zero-Sum Ledger**
   - `backend/app/services/ledger.py` posts balanced `LedgerTransaction`s whose `LedgerEntry` rows always sum to `0`. Account balances are derived from `SUM(amount_kobo)`.
3. **KYC Gating & Data Minimization**
   - Unverified users can add beneficiaries and configure split rules, but disbursements (`POST /accounts/setup`, `POST /splits/run`, `POST /transfers/{id}/retry`) require `kyc_status == "verified"` via Dojah liveness + NIN/BVN face match (`POST /kyc/verify`).
   - Full NIN/BVN numbers and selfies are never stored; only `id_last4` is persisted.
4. **Idempotency & Double-Run Protection**
   - `UNIQUE(user_id, cycle_key)` on `split_runs` prevents a pay cycle from running twice.
   - `UNIQUE(split_run_id, rule_item_id)` on `transfers` prevents paying a rule item twice in one run.
   - Outgoing transfers use `transfer.id` as the Paystack transfer `reference` on initial attempts and ambiguous `pending` retries. Confirmed `failed` / `reversed` transfers reverse the ledger debit idempotently (`transfer_rev:{id}:{attempts}`) before allowing retry.
   - Paystack webhooks (`POST /webhooks/paystack`) verify the HMAC-SHA512 signature on the raw request body and persist `WebhookEvent(provider, event_ref)` before processing.

---

## Local Setup

### 1. Backend (`backend/`)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
# Fill in DATABASE_URL, SUPABASE_URL, PAYSTACK_SECRET_KEY, DOJAH_APP_ID, DOJAH_SECRET_KEY
```

Run tests (uses in-memory SQLite; no Postgres required):

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

Run database migrations and start the API:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

API docs will be available at `http://127.0.0.1:8000/docs`.

### 2. Frontend (`frontend/`)

```powershell
cd frontend
Copy-Item .env.example .env.local
# Fill in VITE_API_URL=http://127.0.0.1:8000, VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY
npm install
npm run dev
```

Open `http://localhost:5173`.

---

## Free Deployment & Scheduler Setup

### Step 1: Supabase (Auth + PostgreSQL)
1. Create a free Supabase project at [supabase.com](https://supabase.com).
2. Copy **Project URL** (`SUPABASE_URL` / `VITE_SUPABASE_URL`), **anon public key** (`VITE_SUPABASE_ANON_KEY`), and the Postgres **Connection string** (`DATABASE_URL`, using the `postgresql+psycopg://...` scheme — prefer the **Session pooler** URI, port 5432, so it works over IPv4).
3. In **Authentication → URL Configuration**, add your deployed Vercel URL to **Site URL** and **Redirect URLs**.

### Step 2: Deploy the API on Vercel (Free Hobby)
1. Import the repo at [vercel.com](https://vercel.com) → **Add New → Project**, set **Root Directory** to `backend` and **Framework Preset** to `Other`. The Python serverless function (`backend/api/index.py`) and its routing (`backend/vercel.json`) are auto-detected.
2. Configure Environment Variables (Project → Settings → Environment Variables):
   - `DATABASE_URL` (Supabase **Session pooler** connection string with the `postgresql+psycopg://` scheme)
   - `SUPABASE_URL`
   - `SUPABASE_JWT_SECRET` (only if using legacy HS256 JWTs)
   - `PAYSTACK_SECRET_KEY` (Paystack Test Secret Key)
   - `PAYSTACK_WEBHOOK_SECRET` (optional `whsec_...` signing secret)
   - `DOJAH_APP_ID` & `DOJAH_SECRET_KEY` (`DOJAH_BASE_URL` defaults to the sandbox)
   - `CRON_SECRET` (random secret string)
   - `CORS_ORIGINS=https://<your-web-app>.vercel.app`
   - Optional email alerts: `RESEND_API_KEY` + `EMAIL_FROM` (or `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`)
3. Run the database migrations once from your machine (serverless functions can't):
   ```bash
   cd backend
   export DATABASE_URL="<the production connection string>"
   alembic upgrade head
   ```
4. Once deployed, confirm `https://<your-api>.vercel.app/health` returns `{"status":"ok"}`.
5. In **Paystack Dashboard → Settings → API Keys & Webhooks**, set the **Test Webhook URL** to:
   `https://<your-api>.vercel.app/webhooks/paystack`

### Step 3: Deploy Frontend on Vercel (Free Hobby)
1. Import the repo in [vercel.com](https://vercel.com) and set **Root Directory** to `frontend`.
2. Add Environment Variables:
   - `VITE_API_URL=https://<your-api>.vercel.app`
   - `VITE_SUPABASE_URL=https://<your-project>.supabase.co`
   - `VITE_SUPABASE_ANON_KEY=<your-anon-key>`
3. Deploy (SPA routes are handled by `frontend/vercel.json`).

### Step 4: Enable Scheduled Splits (GitHub Actions Cron)
1. In your GitHub repository → **Settings → Secrets and variables → Actions**, add:
   - `PAYSPLIT_API_URL` = `https://<your-api>.vercel.app`
   - `CRON_SECRET` = same value configured on Vercel
2. The workflow in `.github/workflows/run-splits.yml` runs daily at `08:00 UTC` (and can also be triggered manually via **Actions → Scheduled Salary Split Runner → Run workflow**).

---

## Live End-to-End Verification & Demo Walkthrough (3–5 Minutes)

1. **Sign Up & Auth (`0:00–0:45`)**
   - Open your live Vercel URL, create an account, and confirm email if prompted by Supabase.
   - Point out the verification banner: unverified users can configure beneficiaries and split rules, while disbursement is gated behind KYC.
2. **Beneficiaries & Split Rule Builder (`0:45–1:45`)**
   - Go to **Beneficiaries**, pick a bank, resolve a test NUBAN account, and save recipients (e.g., Mother, Brother).
   - Go to **Split Rules**, add fixed and percentage allocations plus a **Savings Wallet** allocation, and run the **Live Split Simulator** on `₦600,000`.
3. **KYC Verification & Collection Account Setup (`1:45–2:45`)**
   - Open **Verification & Account**, submit a sandbox NIN/BVN + webcam/uploaded selfie (`POST /kyc/verify`), and verify `KYC Verified` status.
   - Provision the Paystack Dedicated Virtual Account + Savings Wallet (`POST /accounts/setup`).
4. **Simulated Salary Pay-In & Auto-Split (`2:45–3:45`)**
   - Trigger a Paystack test transfer to the dedicated virtual account (or run `python -m scripts.simulate_paystack_webhook --account <DVA> --naira 600000 --url https://<your-api>.vercel.app/webhooks/paystack` with `PAYSTACK_VERIFY_CHARGES=false`).
   - Refresh the **Dashboard**: show the incoming pay-in credited, automatic split executed, Savings Wallet balance increased, and collection account holding only the unallocated remainder.
5. **History, Double-Entry Ledger, Receipts, Statements & Notifications (`3:45–4:45`)**
   - Open the **Notification Bell** to show in-app alerts (`Payment received`, `Split completed`).
   - Open **History & Statements**: inspect a transfer's zero-sum ledger entries, download a **PDF Receipt**, and export a **CSV** or **PDF Statement**.
