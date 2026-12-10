"""Paystack webhook signature checks. Always verify against the RAW request bytes.

- Paystack-Signature (current): "t=<unix>,v1=<key id>:<hex>", HMAC-SHA512 over "<t>.<raw body>"
  keyed with the whsec_ signing secret, rejected if the timestamp is >300s off.
- X-Paystack-Signature (deprecated): hex HMAC-SHA512 of the raw body keyed with the secret key.
"""
import hashlib
import hmac
import re
import time

TOLERANCE_SECONDS = 300
_DIGITS = re.compile(r"[0-9]+")
_HEX512 = re.compile(r"[0-9a-f]{128}")


def verify_signed_header(
    raw_body: bytes, header: str | None, secrets: list[str], now: int | None = None
) -> str | None:
    """Return the key id of the matching v1 signature, or None."""
    if not isinstance(raw_body, bytes) or not header:
        return None
    t = None
    entries: list[tuple[str, str]] = []
    for part in header.split(","):
        key, sep, value = part.partition("=")
        if not sep:
            continue
        key, value = key.strip(), value.strip()
        if key == "t":
            if t is not None or not _DIGITS.fullmatch(value):
                return None
            t = int(value)
        elif key == "v1":
            kid, sep, hex_sig = value.partition(":")
            if sep:
                entries.append((kid, hex_sig))
    if t is None or not entries:
        return None
    now = int(time.time()) if now is None else now
    if abs(now - t) > TOLERANCE_SECONDS:
        return None
    message = str(t).encode("ascii") + b"." + raw_body
    for secret in secrets:
        if not secret:
            continue
        expected = hmac.new(secret.encode("utf-8"), message, hashlib.sha512).hexdigest()
        for kid, hex_sig in entries:
            if _HEX512.fullmatch(hex_sig) and hmac.compare_digest(expected, hex_sig):
                return kid
    return None


def verify_legacy_signature(raw_body: bytes, signature: str | None, secret_key: str) -> bool:
    if not signature or not secret_key or not _HEX512.fullmatch(signature):
        return False
    expected = hmac.new(secret_key.encode("utf-8"), raw_body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature)
