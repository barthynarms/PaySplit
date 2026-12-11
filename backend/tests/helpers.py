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
        self.banks = [
            {"name": "Access Bank", "code": "044", "active": True},
            {"name": "GTBank", "code": "058", "active": True},
        ]
        self.resolved_account_name = "ADA OBI"
        self.recipient_calls = []
        self.transfer_calls = []
        self.transfer_responses = {}
        self.transfer_error = None
        self.transfer_verify_data: dict | None = {"status": "success"}

    def get_or_create_customer(self, **kw):
        self.created.append(kw)
        return "CUS_fake123"

    def create_dedicated_account(self, **kw):
        return {"account_number": "9930000123", "bank": {"name": "Test Bank"}, "account_name": "ADA"}

    def verify_transaction(self, reference):
        if self.verify_error:
            raise self.verify_error
        return self.verify_data

    def list_banks(self, *, country="nigeria"):
        return self.banks

    def resolve_account(self, *, account_number, bank_code):
        return {"account_number": account_number, "account_name": self.resolved_account_name}

    def create_transfer_recipient(self, *, name, account_number, bank_code):
        self.recipient_calls.append({"name": name, "account_number": account_number, "bank_code": bank_code})
        return f"RCP_{len(self.recipient_calls)}"

    def initiate_transfer(self, *, amount_kobo, recipient_code, reference, reason):
        self.transfer_calls.append(
            {
                "amount_kobo": amount_kobo,
                "recipient_code": recipient_code,
                "reference": reference,
                "reason": reason,
            }
        )
        if self.transfer_error is not None:
            raise self.transfer_error
        if reference in self.transfer_responses:
            return self.transfer_responses[reference]
        return {"transfer_code": f"TRF_{len(self.transfer_calls)}", "status": "pending"}

    def verify_transfer(self, reference):
        data = dict(self.transfer_verify_data or {})
        data.setdefault("reference", reference)
        return data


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
