import hashlib
import hmac

from app.services.webhook_signature import verify_legacy_signature, verify_signed_header

BODY = b'{"event":"charge.success","data":{"amount":100}}'
SECRET = "whsec_test_secret"
NOW = 1_760_270_400


def sign(body, secret, t):
    return hmac.new(secret.encode(), str(t).encode() + b"." + body, hashlib.sha512).hexdigest()


def header(*sigs, t=NOW):
    return f"t={t}," + ",".join(f"v1={kid}:{sig}" for kid, sig in sigs)


def test_valid_signature_returns_key_id():
    h = header(("whk_1", sign(BODY, SECRET, NOW)))
    assert verify_signed_header(BODY, h, [SECRET], now=NOW) == "whk_1"


def test_tampered_body_fails():
    h = header(("whk_1", sign(BODY, SECRET, NOW)))
    assert verify_signed_header(BODY + b" ", h, [SECRET], now=NOW) is None


def test_wrong_secret_fails():
    h = header(("whk_1", sign(BODY, "whsec_other", NOW)))
    assert verify_signed_header(BODY, h, [SECRET], now=NOW) is None


def test_old_or_future_timestamp_is_rejected():
    h = header(("whk_1", sign(BODY, SECRET, NOW)))
    assert verify_signed_header(BODY, h, [SECRET], now=NOW + 301) is None
    assert verify_signed_header(BODY, h, [SECRET], now=NOW - 301) is None
    assert verify_signed_header(BODY, h, [SECRET], now=NOW + 300) == "whk_1"


def test_two_signatures_during_rotation():
    h = header(("whk_old", sign(BODY, "whsec_old", NOW)), ("whk_new", sign(BODY, SECRET, NOW)))
    assert verify_signed_header(BODY, h, [SECRET], now=NOW) == "whk_new"


def test_malformed_headers_fail():
    for bad in [None, "", "garbage", "t=abc,v1=x:y", f"t={NOW}", f"t={NOW},v1=nokid", f"t={NOW},t={NOW},v1=a:b"]:
        assert verify_signed_header(BODY, bad, [SECRET], now=NOW) is None


def test_legacy_signature():
    sig = hmac.new(b"sk_test_x", BODY, hashlib.sha512).hexdigest()
    assert verify_legacy_signature(BODY, sig, "sk_test_x")
    assert not verify_legacy_signature(BODY + b"x", sig, "sk_test_x")
    assert not verify_legacy_signature(BODY, sig.upper(), "sk_test_x")
    assert not verify_legacy_signature(BODY, None, "sk_test_x")
    assert not verify_legacy_signature(BODY, sig, "")
