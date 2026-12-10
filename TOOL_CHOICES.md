# PaySplit — Tool-Choice Writeup

This document explains every tool, language, framework, sandbox provider, and hosting platform chosen for PaySplit and why each was selected.

---

## 1. Backend Language & Framework: Python + FastAPI

- **Choice:** Python 3.12+ with **FastAPI**, **SQLAlchemy 2.0**, **Alembic**, and **Pydantic v2**.
- **Why:**
  - Fintech correctness hinges on strict input validation and explicit schemas. FastAPI + Pydantic v2 validates every boundary (11-digit NIN/BVN, 10-digit NUBAN, positive integer kobo amounts, basis-point bounds `1..10000`, `cycle_day` `1..28`) before business logic executes.
  - SQLAlchemy 2.0 gives direct control over database transactions, row-level constraints (`CheckConstraint`, `UniqueConstraint`, partial unique indexes), and explicit `commit`/`rollback` boundaries around external payment calls.
  - Alembic provides deterministic, version-controlled schema migrations (`backend/migrations/versions/0001_initial_schema.py`) across local development and hosted PostgreSQL.

## 2. Database & Authentication: Supabase (PostgreSQL + Auth)

- **Choice:** **Supabase** for both managed **PostgreSQL** and **Authentication**.
- **Why:**
  - **PostgreSQL** enforces financial invariants at the database layer—not just in application code—such as `UNIQUE(user_id, cycle_key)` on `split_runs` (preventing double-execution of a pay cycle) and `UNIQUE(split_run_id, rule_item_id)` on `transfers` (preventing duplicate payouts).
  - **Supabase Auth** provides email/password signup, session management, and JWT issuance on a generous free tier. Our backend (`app/auth.py`) verifies tokens statelessly against Supabase's JWKS endpoint (`ES256`/`RS256`/`EdDSA`) as well as legacy `HS256` secrets, eliminating the need to maintain custom password hashing, token rotation, and email verification infrastructure.

## 3. Identity Verification (KYC) Sandbox: Dojah

- **Choice:** **Dojah** (`https://sandbox.dojah.io`).
- **Why:**
  - PaySplit requires Nigerian KYC (NIN/BVN + liveness verification). Dojah provides dedicated sandbox APIs for both **ML Liveness** (`/api/v1/ml/liveness`) and **NIN/BVN selfie verification** (`/api/v1/kyc/nin/verify`, `/api/v1/kyc/bvn/verify`) under one free developer account.
  - We execute liveness first and only run NIN/BVN face matching when liveness passes, reducing unnecessary verification calls and blocking spoofed uploads. Only `id_last4` is stored locally.

## 4. Payments & Virtual Accounts Sandbox: Paystack

- **Choice:** **Paystack** (Test Mode).
- **Why:**
  - Paystack supports the complete PaySplit money flow in a single free sandbox:
    1. **Dedicated Virtual Accounts** (`POST /customer`, `POST /dedicated_account`) so each verified user gets a collection account number where salary arrives without debiting external cards/accounts.
    2. **Bank Directory & NUBAN Resolution** (`GET /bank`, `GET /bank/resolve`) for validating beneficiary bank details before saving.
    3. **Transfer Recipients & Payouts** (`POST /transferrecipient`, `POST /transfer`) with client-supplied idempotency references (`transfer.id`) so retries never double-pay.
    4. **Signed Webhooks** (`charge.success`, `transfer.success`, `transfer.failed`, `transfer.reversed`) verified via HMAC-SHA512 against the raw body and re-checked via `GET /transaction/verify/{reference}`.

## 5. Frontend Stack: React + TypeScript + Vite

- **Choice:** **React 18**, **TypeScript**, **Vite**, **React Router**, **Lucide React**, and **jsPDF**.
- **Why:**
  - **TypeScript** ensures request/response contracts (especially integer `*_kobo` and `basis_points` fields) match the FastAPI API at compile time.
  - **Vite** produces fast, lightweight static bundles ready for zero-config hosting on Vercel.
  - **jsPDF** generates genuine downloadable **PDF receipts** and **PDF statements** directly in the browser alongside the backend's **CSV statement export** (`GET /statements/export`) and **HTML/TXT receipts**.
  - Custom CSS variables (`frontend/src/styles/app.css`) keep bundle size minimal, enforce consistent WCAG contrast, and provide `:focus-visible` keyboard navigation without heavy UI framework lock-in.

## 6. Email & In-App Notifications: Ledger-Linked DB Notifications + Resend / SMTP

- **Choice:** First-class `notifications` table in PostgreSQL for in-app alerts, paired with **Resend** HTTP API (free tier) or standard **SMTP** (`smtplib`).
- **Why:**
  - Persisting `Notification` rows inside the backend gives instant, reliable in-app notifications for KYC results, incoming pay-ins, completed splits, and failed transfers.
  - Resend's REST API requires only `httpx` (already a backend dependency) and a free API key, while SMTP serves as a universal fallback—both wrapped in best-effort error handling so an email provider outage never rolls back a financial transaction.

## 7. Hosting & Scheduling (Free Tier): Render + Vercel + GitHub Actions

- **Choice:**
  - **Backend API:** **Render** (Free Web Service using `render.yaml` / `backend/Dockerfile`).
  - **Frontend Web App:** **Vercel** (Free Hobby plan with `frontend/vercel.json` SPA rewrites).
  - **Pay-Cycle Scheduler:** **GitHub Actions** (`.github/workflows/run-splits.yml`).
- **Why:**
  - **Vercel** is purpose-built for static Vite/React apps with automatic HTTPS and preview deployments.
  - **Render** runs Python/FastAPI natively with `alembic upgrade head` on startup and a `/health` check endpoint.
  - **GitHub Actions** provides free, version-controlled `cron` scheduling without requiring a separate paid worker dyno or Redis/Celery cluster; the endpoint `POST /cron/run-splits` is protected by `X-Cron-Secret` (`hmac.compare_digest`) and backed by database cycle locks (`UNIQUE(user_id, cycle_key)`), making scheduled triggers safe even if re-run manually.

## 8. Testing & Quality Tooling: pytest + httpx.MockTransport + SQLite

- **Choice:** **pytest** with FastAPI `TestClient`, in-memory **SQLite**, and `httpx.MockTransport`.
- **Why:**
  - Backend unit and integration tests run in seconds with zero external network or database setup, verifying split math, zero-sum ledger invariants, Paystack/Dojah client payloads, webhook replay protection, transfer failure reversals, and retry idempotency.
