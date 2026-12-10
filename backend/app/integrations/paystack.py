from urllib.parse import quote

import httpx

from app.config import settings


class PaystackError(RuntimeError):
    pass


class PaystackClient:
    def __init__(self, *, secret_key: str | None = None, base_url: str | None = None, transport=None):
        self._key = settings.paystack_secret_key if secret_key is None else secret_key
        self._base = (base_url or settings.paystack_base_url).rstrip("/")
        self._transport = transport

    def _request(self, method: str, path: str, **kwargs) -> dict:
        if not self._key:
            raise PaystackError("PAYSTACK_SECRET_KEY is not configured")
        try:
            with httpx.Client(base_url=self._base, timeout=30, transport=self._transport) as client:
                resp = client.request(
                    method, path, headers={"Authorization": f"Bearer {self._key}"}, **kwargs
                )
        except httpx.HTTPError as exc:
            raise PaystackError("could not reach Paystack") from exc
        try:
            body = resp.json()
        except ValueError:
            raise PaystackError(f"Paystack returned an invalid response (HTTP {resp.status_code})") from None
        if resp.status_code >= 400 or not body.get("status"):
            raise PaystackError(str(body.get("message") or f"Paystack error (HTTP {resp.status_code})"))
        return body

    def get_or_create_customer(self, *, email: str, first_name: str, last_name: str, phone: str) -> str:
        payload = {"email": email, "first_name": first_name, "last_name": last_name, "phone": phone}
        try:
            body = self._request("POST", "/customer", json=payload)
        except PaystackError:
            # The customer may already exist: look them up by email instead.
            body = self._request("GET", f"/customer/{quote(email, safe='')}")
        code = (body.get("data") or {}).get("customer_code")
        if not code:
            raise PaystackError("Paystack did not return a customer code")
        return code

    def create_dedicated_account(self, *, customer_code: str, preferred_bank: str) -> dict:
        body = self._request(
            "POST", "/dedicated_account", json={"customer": customer_code, "preferred_bank": preferred_bank}
        )
        return body.get("data") or {}

    def verify_transaction(self, reference: str) -> dict:
        body = self._request("GET", f"/transaction/verify/{quote(reference, safe='')}")
        return body.get("data") or {}
