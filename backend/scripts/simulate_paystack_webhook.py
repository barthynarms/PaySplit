"""Send a signed fake charge.success to your LOCAL server (for demos and debugging).

Usage (from the backend folder, virtual environment active):
    python -m scripts.simulate_paystack_webhook --account 9930000123 --naira 600000

For the fake reference to be accepted, set PAYSTACK_VERIFY_CHARGES=false in your .env,
because Paystack has never seen this transaction. Real test payments (via the Paystack
demo bank app) work with verification turned on.
"""
import argparse
import hashlib
import hmac
import json
import uuid

import httpx

from app.config import settings

parser = argparse.ArgumentParser()
parser.add_argument("--account", required=True, help="the collection account number")
parser.add_argument("--naira", type=int, required=True, help="whole naira to credit")
parser.add_argument("--url", default="http://127.0.0.1:8000/webhooks/paystack")
args = parser.parse_args()

payload = {
    "event": "charge.success",
    "data": {
        "id": uuid.uuid4().int % 10**10,
        "reference": f"sim_{uuid.uuid4().hex[:16]}",
        "amount": args.naira * 100,
        "currency": "NGN",
        "channel": "dedicated_nuban",
        "authorization": {
            "channel": "dedicated_nuban",
            "receiver_bank_account_number": args.account,
        },
    },
}
raw = json.dumps(payload).encode()
signature = hmac.new(settings.paystack_secret_key.encode(), raw, hashlib.sha512).hexdigest()
resp = httpx.post(
    args.url, content=raw, headers={"Content-Type": "application/json", "x-paystack-signature": signature}
)
print(resp.status_code, resp.text)
