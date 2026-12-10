import time
import uuid
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import func, select

from app import auth as auth_module
from app.config import settings
from app.models import User
from tests.helpers import auth, make_token


def test_missing_token_is_401(client):
    assert client.get("/me").status_code == 401


def test_valid_token_returns_profile_and_creates_user_once(client, session):
    uid = uuid.uuid4()
    for _ in range(2):
        resp = client.get("/me", headers=auth(uid))
        assert resp.status_code == 200
        assert resp.json()["email"] == "ada@example.com"
        assert resp.json()["kyc_status"] == "none"
    assert session.scalar(select(func.count()).select_from(User)) == 1


@pytest.mark.parametrize(
    "token",
    [
        make_token(exp=int(time.time()) - 10),  # expired
        make_token(aud="something-else"),  # wrong audience
        make_token(secret="not-the-secret"),  # bad signature
        jwt.encode({"sub": str(uuid.uuid4()), "aud": "authenticated", "exp": int(time.time()) + 60}, None, algorithm="none"),
        "garbage",
    ],
)
def test_bad_tokens_are_401(client, token):
    resp = client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def test_hs256_rejected_when_no_shared_secret(client, monkeypatch):
    monkeypatch.setattr(settings, "supabase_jwt_secret", "")
    assert client.get("/me", headers=auth(uuid.uuid4())).status_code == 401


def test_issuer_is_checked_when_project_url_is_set(client, monkeypatch):
    monkeypatch.setattr(settings, "supabase_url", "https://abc.supabase.co")
    good = make_token(iss="https://abc.supabase.co/auth/v1")
    bad = make_token(iss="https://evil.example.com/auth/v1")
    assert client.get("/me", headers={"Authorization": f"Bearer {good}"}).status_code == 200
    assert client.get("/me", headers={"Authorization": f"Bearer {bad}"}).status_code == 401


def test_asymmetric_token_verified_with_jwks(client, monkeypatch):
    private = ec.generate_private_key(ec.SECP256R1())

    class FakeJwks:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=private.public_key())

    monkeypatch.setattr(auth_module, "_jwks", lambda: FakeJwks())
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "email": "e@x.com", "aud": "authenticated", "exp": int(time.time()) + 60},
        private,
        algorithm="ES256",
        headers={"kid": "k1"},
    )
    assert client.get("/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200

    other = ec.generate_private_key(ec.SECP256R1())
    forged = jwt.encode(
        {"sub": str(uuid.uuid4()), "email": "e@x.com", "aud": "authenticated", "exp": int(time.time()) + 60},
        other,
        algorithm="ES256",
    )
    assert client.get("/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
