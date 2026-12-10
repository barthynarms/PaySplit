import time
import uuid

import jwt


def make_token(user_id=None, email="ada@example.com", secret="test-secret", **overrides):
    claims = {
        "sub": str(user_id or uuid.uuid4()),
        "email": email,
        "aud": "authenticated",
        "exp": int(time.time()) + 3600,
    }
    claims.update(overrides)
    return jwt.encode(claims, secret, algorithm="HS256")


def auth(user_id, **kw):
    return {"Authorization": f"Bearer {make_token(user_id, **kw)}"}


class FakePaystack:
    def __init__(self):
        self.verify_data = None
        self.verify_error = None
        self.created = []

    def get_or_create_customer(self, **kw):
        self.created.append(kw)
        return "CUS_fake123"

    def create_dedicated_account(self, **kw):
        return {"account_number": "9930000123", "bank": {"name": "Test Bank"}, "account_name": "ADA"}

    def verify_transaction(self, reference):
        if self.verify_error:
            raise self.verify_error
        return self.verify_data


class FakeDojah:
    def __init__(self, *, live=True, match=True, error=None, liveness_error=None):
        from app.integrations.dojah import FaceMatchResult, LivenessResult

        self._live = LivenessResult(passed=live, probability=98.0 if live else 5.0)
        self._match = FaceMatchResult(match=match, confidence=99.0 if match else 20.0)
        self._error = error
        self._liveness_error = liveness_error
        self.verify_calls = 0

    def check_liveness(self, image):
        if self._liveness_error:
            raise self._liveness_error
        return self._live

    def verify_selfie(self, id_type, id_number, image):
        self.verify_calls += 1
        if self._error:
            raise self._error
        return self._match
