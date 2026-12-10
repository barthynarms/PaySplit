import json

import httpx
import pytest

from app.integrations.dojah import DojahClient, DojahError
from app.integrations.paystack import PaystackClient, PaystackError


def dojah(handler, **kw):
    return DojahClient(app_id="app1", secret_key="secret1", base_url="https://dojah.test",
                       transport=httpx.MockTransport(handler), **kw)


def test_dojah_sends_secret_without_bearer_and_parses_liveness():
    seen = {}

    def handler(request):
        seen["auth"], seen["app"], seen["path"] = request.headers["authorization"], request.headers["appid"], request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"entity": {"face": {"face_detected": True, "multiface_detected": False},
                                                    "liveness": {"liveness_check": True, "liveness_probability": 98}}})

    result = dojah(handler).check_liveness("abc")
    assert result.passed and result.probability == 98
    assert seen == {"auth": "secret1", "app": "app1", "path": "/api/v1/ml/liveness", "body": {"image": "abc"}}


@pytest.mark.parametrize(
    "entity",
    [
        {"face": {"face_detected": True}, "liveness": {"liveness_check": False, "liveness_probability": 0.01}},
        {"face": {"face_detected": True}, "liveness": {"liveness_check": True, "liveness_probability": 40}},
        {"face": {"face_detected": False}, "liveness": {"liveness_check": True, "liveness_probability": 99}},
        {"face": {"face_detected": True, "multiface_detected": True}, "liveness": {"liveness_check": True, "liveness_probability": 99}},
        {},
    ],
)
def test_dojah_liveness_failures(entity):
    client = dojah(lambda r: httpx.Response(200, json={"entity": entity}))
    assert client.check_liveness("abc").passed is False


def test_dojah_selfie_endpoints_and_match_parsing():
    calls = []

    def handler(request):
        calls.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"entity": {"selfie_verification": {"confidence_value": 99.5, "match": True}}})

    client = dojah(handler)
    assert client.verify_selfie("NIN", "70123456789", "img").match is True
    assert client.verify_selfie("BVN", "22222222222", "img").confidence == 99.5
    assert calls[0] == ("/api/v1/kyc/nin/verify", {"nin": "70123456789", "selfie_image": "img"})
    assert calls[1] == ("/api/v1/kyc/bvn/verify", {"bvn": "22222222222", "selfie_image": "img"})


def test_dojah_errors_carry_status_code_and_hide_body():
    client = dojah(lambda r: httpx.Response(402, json={"error": "secret details"}))
    with pytest.raises(DojahError) as exc:
        client.check_liveness("abc")
    assert exc.value.status_code == 402 and "secret" not in str(exc.value)


def test_dojah_requires_credentials():
    with pytest.raises(DojahError):
        DojahClient(app_id="", secret_key="").check_liveness("abc")


def paystack(handler):
    return PaystackClient(secret_key="sk_test_1", base_url="https://paystack.test", transport=httpx.MockTransport(handler))


def test_paystack_creates_dva_for_customer():
    def handler(request):
        assert request.headers["authorization"] == "Bearer sk_test_1"
        assert json.loads(request.content) == {"customer": "CUS_1", "preferred_bank": "test-bank"}
        return httpx.Response(200, json={"status": True, "data": {"account_number": "9930000123", "bank": {"name": "Test"}}})

    data = paystack(handler).create_dedicated_account(customer_code="CUS_1", preferred_bank="test-bank")
    assert data["account_number"] == "9930000123"


def test_paystack_existing_customer_falls_back_to_lookup():
    def handler(request):
        if request.method == "POST":
            return httpx.Response(400, json={"status": False, "message": "Customer already exists"})
        assert request.url.raw_path == b"/customer/ada%40example.com"
        return httpx.Response(200, json={"status": True, "data": {"customer_code": "CUS_old"}})

    code = paystack(handler).get_or_create_customer(email="ada@example.com", first_name="A", last_name="B", phone="1")
    assert code == "CUS_old"


def test_paystack_error_paths():
    with pytest.raises(PaystackError):
        paystack(lambda r: httpx.Response(200, json={"status": False, "message": "nope"})).verify_transaction("r")
    with pytest.raises(PaystackError):
        paystack(lambda r: httpx.Response(502, text="<html>")).verify_transaction("r")
    with pytest.raises(PaystackError):
        PaystackClient(secret_key="").verify_transaction("r")


def test_paystack_reference_is_url_encoded():
    def handler(request):
        assert request.url.raw_path == b"/transaction/verify/a%2Fb%20c"
        return httpx.Response(200, json={"status": True, "data": {"status": "success"}})

    assert paystack(handler).verify_transaction("a/b c")["status"] == "success"
