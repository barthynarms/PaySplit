# PaySplit — Technology and Tool Choices

This document explains the technologies and services selected to build PaySplit and how they support the assessment requirements.

## 1. Backend: Python and FastAPI

**Selected technologies:** Python, FastAPI, SQLAlchemy and Alembic.

Reasons for selection:

- Python provides readable and maintainable business logic.
- FastAPI provides REST API development, request validation and automatic API documentation.
- SQLAlchemy supports relational database models and transaction management.
- Alembic provides version-controlled database migrations.
- The framework supports automated API and integration testing.

## 2. Frontend: React, TypeScript and Vite

**Selected technologies:** React 18, TypeScript, Vite and React Router.

Reasons for selection:

- React supports reusable application components.
- TypeScript improves reliability through static type checking.
- Vite provides fast development and production builds.
- React Router manages navigation.
- jsPDF supports downloadable PDF receipts and statements.

## 3. Database and Authentication: Supabase

**Selected service:** Supabase Auth and PostgreSQL.

Reasons for selection:

- Supabase Auth provides user registration, login and session management.
- PostgreSQL provides relational data storage and database constraints.
- JWT verification protects authenticated API endpoints.
- The managed service reduces infrastructure setup and supports rapid development.

## 4. Identity Verification: Dojah Sandbox

**Selected service:** Dojah sandbox.

Website: https://sandbox.dojah.io

Reasons for selection:

- The assessment requires Nigerian identity verification.
- Dojah provides NIN and BVN verification endpoints.
- Its liveness service supports selfie-based identity checks.
- KYC status is used to control account provisioning and disbursement.

The implementation is designed to avoid storing full identity numbers and selfie images.

**Assessment status:** The integration is implemented, but the deployed sandbox verification process was not confirmed end-to-end during the assessment period. This remains an outstanding verification item.

## 5. Payments: Paystack Test Mode

**Selected service:** Paystack.

Reasons for selection:

- Supports Nigerian bank account resolution.
- Supports transfer recipients and bank transfers.
- Supports dedicated virtual accounts.
- Provides webhook notifications for payment events.
- Test mode allows integration testing without real-money transactions.

Webhook signature verification, event deduplication and transfer references are used to improve payment-processing safety.

**Assessment status:** The integration and automated tests are present. A complete deployed sandbox salary-pay-in-to-beneficiary-payout journey should only be claimed after successful end-to-end verification.

## 6. Hosting: Vercel

**Selected service:** Vercel for both frontend and backend hosting.

Reasons for selection:

- Supports React and Vite frontend deployments.
- Supports the deployed FastAPI backend configuration.
- Provides HTTPS and Git-based deployment workflows.
- Offers a free Hobby tier suitable for assessment deployment.

Deployment URLs:

- Frontend: https://paysplit-web-psi.vercel.app/
- Backend: https://paysplit-api-six.vercel.app/
- API documentation: https://paysplit-api-six.vercel.app/docs

The backend health endpoint and API documentation were successfully checked after deployment.

## 7. Scheduled Jobs: GitHub Actions

**Selected service:** GitHub Actions.

Reasons for selection:

- Supports scheduled workflows.
- Integrates directly with the project repository.
- Can call the protected split-processing endpoint.
- Avoids requiring a separate continuously running worker for the assessment.

The scheduled endpoint uses a secret to restrict unauthorized requests.

## 8. Testing: pytest

**Selected tools:** pytest, FastAPI TestClient, SQLite and HTTPX test transports.

Reasons for selection:

- Supports automated backend testing.
- Tests can run without live provider calls.
- SQLite provides an isolated testing database.
- HTTPX transports allow provider responses to be tested.
- Tests cover split calculations, ledger behavior, KYC logic, integrations and webhook processing.

**Recorded result:** 112 backend tests passed.

Automated tests demonstrate application behavior but do not replace live sandbox verification.

## 9. Financial Safety Decisions

PaySplit uses the following safeguards:

- Money is stored in integer kobo.
- Percentages are represented in basis points.
- Percentage allocations are rounded down to whole kobo.
- Ledger entries are balanced.
- Database constraints protect against duplicate split runs and transfers.
- Webhook signatures are verified before processing.
- Webhook events are deduplicated.
- KYC is required before account provisioning and disbursement.

## 10. Cost Considerations

The selected services were chosen to support development within free-tier and sandbox limits:

| Service | Purpose |
|---|---|
| Supabase | Authentication and PostgreSQL |
| Dojah Sandbox | Identity verification |
| Paystack Test Mode | Payments and transfers |
| Vercel | Frontend and backend hosting |
| GitHub Actions | Scheduled processing |
| pytest | Automated testing |

No real-money payment processing is intended for this assessment.

Free-tier limits and provider sandbox availability may vary.
