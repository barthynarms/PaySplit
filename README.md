# PaySplit

PaySplit is a full-stack salary allocation application that automatically distributes incoming salary payments between savings and beneficiaries according to user-defined fixed-amount and percentage split rules.

## Live deployment

- **Frontend:** https://paysplit-web-psi.vercel.app/
- **Backend API:** https://paysplit-api-six.vercel.app/
- **API Documentation:** https://paysplit-api-six.vercel.app/docs
- **GitHub Repository:** https://github.com/barthynarms/PaySplit

## Project Overview

PaySplit helps users manage their income by defining how incoming salary payments should be allocated.

The intended workflow is:

1. Users register and log in.
2. Users add beneficiaries and configure split rules.
3. Users complete identity verification through Dojah.
4. After successful KYC, PaySplit provisions a dedicated Paystack collection account and savings wallet.
5. Incoming salary payments trigger the configured allocation rules.
6. The application records transactions, ledger entries, transfer statuses, receipts and notifications.

## Project Demo

Watch the PaySplit application demonstration:

**Watch Demo Video:** https://youtu.be/fbrheF5o_MM
The video demonstrates the application's dashboard, beneficiary management, salary split rules, transaction records, and backend API documentation.

## Main Features

- User authentication using Supabase Auth.
- Beneficiary management.
- Nigerian bank listing and account resolution through Paystack.
- Fixed-amount and percentage split rules.
- Split preview and calculation.
- Savings wallet and collection account functionality.
- Dojah NIN/BVN and selfie/liveness KYC integration.
- Paystack dedicated virtual account and transfer integration.
- Automatic and manual split processing.
- Transaction history and receipts.
- Account statements and exports.
- In-app notifications.
- Scheduled split processing.
- Double-entry financial ledger.

**Important assessment limitation:** The deployed backend health endpoint and API documentation have been verified. The backend automated test suite completed with 112 passing tests. However, the Dojah sandbox KYC flow has not been confirmed end-to-end. Consequently, successful KYC, dedicated account provisioning and beneficiary payouts should not be claimed as live-verified.

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Authentication | Supabase Auth |
| KYC | Dojah Sandbox |
| Payments | Paystack Test Mode |
| PDF Generation | jsPDF |
| Testing | pytest |
| Hosting | Vercel |
| Scheduled Jobs | GitHub Actions |

## Financial Safety and Correctness

- Monetary values are represented in integer kobo rather than floating-point naira.
- Percentage allocations use basis points (10% = 1,000 basis points).
- Percentage allocations are rounded down to whole kobo.
- Unallocated balances remain in the collection account.
- Ledger transactions use balanced debit and credit entries.
- Database uniqueness constraints help prevent duplicate split executions and transfers.
- Paystack webhook signatures are verified using HMAC-SHA512.
- Webhook events are deduplicated before processing.
- KYC verification is required before account provisioning and disbursement.
- Full NIN/BVN numbers and selfie images are not intended to be stored.

## Repository Structure

```text
PaySplit/
├── backend/
│   ├── app/
│   │   ├── integrations/
│   │   ├── routers/
│   │   └── services/
│   ├── migrations/
│   ├── tests/
│   ├── api/
│   ├── scripts/
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── pages/
│   │   ├── components/
│   │   ├── context/
│   │   └── api/
│   └── package.json
├── .github/
│   └── workflows/
├── README.md
└── TOOL_CHOICES.md
```

## Local Installation

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Configure the required environment variables in `backend/.env`.

Run database migrations:

```powershell
alembic upgrade head
```

Start the API:

```powershell
uvicorn app.main:app --reload
```

API documentation:

```text
http://127.0.0.1:8000/docs
```

Run automated tests:

```powershell
python -m pytest -v
```

The recorded backend test result is **112 passed**.

### Frontend

Open another terminal:

```powershell
cd frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

Configure the frontend environment variables:

```text
VITE_API_URL
VITE_SUPABASE_URL
VITE_SUPABASE_ANON_KEY
```

Open:

```text
http://localhost:5173
```

## Environment Configuration

### Backend environment variables

Refer to `backend/.env.example`.

Important variables include:

- `DATABASE_URL`
- `SUPABASE_URL`
- `SUPABASE_JWT_SECRET`
- `PAYSTACK_SECRET_KEY`
- `PAYSTACK_WEBHOOK_SECRET`
- `DOJAH_APP_ID`
- `DOJAH_SECRET_KEY`
- `DOJAH_BASE_URL`
- `CRON_SECRET`
- `CORS_ORIGINS`

### Frontend environment variables

Refer to `frontend/.env.example`.

- `VITE_API_URL`
- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_ANON_KEY`

Never commit secret keys, database passwords or private credentials.

## Deployment

The frontend and backend are deployed separately on Vercel.

### Backend

- Root directory: `backend`
- URL: https://paysplit-api-six.vercel.app/
- Health endpoint: https://paysplit-api-six.vercel.app/health
- API documentation: https://paysplit-api-six.vercel.app/docs

### Frontend

- Root directory: `frontend`
- URL: https://paysplit-web-psi.vercel.app/

The frontend uses `VITE_API_URL` to communicate with the deployed backend.

### Scheduled processing

GitHub Actions is used for scheduled split processing. The workflow calls the protected backend cron endpoint using configured repository secrets.

## Assessment Demonstration

Suggested 3–5 minute walkthrough:

1. Show user authentication and the dashboard.
2. Demonstrate beneficiary management.
3. Demonstrate fixed and percentage split rules and the split preview.
4. Show transaction history, notifications, receipts and statements where available.
5. Explain the integer-kobo calculation, double-entry ledger, webhook verification and idempotency safeguards.
6. Explain the Dojah sandbox limitation honestly.

Do not present an unverified KYC or payment flow as successfully completed.

## Known Limitations and Future Verification

- Complete the Dojah sandbox liveness and NIN/BVN verification journey.
- Verify dedicated account and savings wallet provisioning after successful KYC.
- Complete a Paystack sandbox salary pay-in through webhook processing.
- Verify automatic beneficiary transfers and ledger balances end-to-end.
- Confirm scheduled processing and notification delivery.

## Security

PaySplit is intended for sandbox assessment testing.

- Use Paystack test credentials.
- Use Dojah sandbox credentials.
- Do not use real money for assessment testing.
- Do not expose NIN/BVN details or selfie images.
- Keep all private credentials outside version control.
