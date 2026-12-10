import base64
import uuid

import pytest
from sqlalchemy import select

from app.config import settings
from app.deps import get_dojah
from app.integrations.dojah import DojahError
from app.models import KycRecord, User
from tests.helpers import FakeDojah, auth

SELFIE = base64.b64encode(b"x" * 300).decode()
BODY = {"id_type": "NIN", "id_number": "70123456789", "selfie_image": SELFIE}


@pytest.fixture()
def api(client):
    from app.main import app

    def use(dojah):
        app.dependency_overrides[get_dojah] = lambda: dojah

    yield client, use
    app.dependency_overrides.pop(get_dojah, None)


def status_of(session, uid):
    session.expire_all()
    return session.get(User, uid).kyc_status


def test_successful_verification(api, session):
    client, use = api
    uid = uuid.uuid4()
    use(FakeDojah())
    resp = client.post("/kyc/verify", json=BODY, headers=auth(uid))
    assert resp.status_code == 200
    assert resp.json() == {"status": "verified", "liveness_passed": True, "face_match": True}
    assert status_of(session, uid) == "verified"
    record = session.scalar(select(KycRecord))
    assert record.id_last4 == "6789" and record.liveness_passed is True and record.status == "verified"


def test_full_id_number_and_selfie_are_never_stored(api, session):
    client, use = api
    use(FakeDojah())
    client.post("/kyc/verify", json=BODY, headers=auth(uuid.uuid4()))
    record = session.scalar(select(KycRecord))
    stored = " ".join(str(getattr(record, c.name)) for c in KycRecord.__table__.columns)
    assert "70123456789" not in stored and SELFIE not in stored


def test_failed_liveness_skips_face_match(api, session):
    client, use = api
    uid = uuid.uuid4()
    dojah = FakeDojah(live=False)
    use(dojah)
    resp = client.post("/kyc/verify", json=BODY, headers=auth(uid))
    assert resp.json() == {"status": "failed", "liveness_passed": False, "face_match": None}
    assert dojah.verify_calls == 0
    assert status_of(session, uid) == "failed"


def test_face_mismatch_fails(api, session):
    client, use = api
    uid = uuid.uuid4()
    use(FakeDojah(match=False))
    assert client.post("/kyc/verify", json=BODY, headers=auth(uid)).json()["status"] == "failed"
    assert status_of(session, uid) == "failed"


def test_provider_rejecting_the_details_counts_as_failed(api, session):
    client, use = api
    uid = uuid.uuid4()
    use(FakeDojah(error=DojahError("not found", 404)))
    resp = client.post("/kyc/verify", json=BODY, headers=auth(uid))
    assert resp.status_code == 200 and resp.json()["status"] == "failed"


def test_provider_outage_returns_502_and_does_not_verify(api, session):
    client, use = api
    uid = uuid.uuid4()
    use(FakeDojah(liveness_error=DojahError("down", 500)))
    assert client.post("/kyc/verify", json=BODY, headers=auth(uid)).status_code == 502
    assert status_of(session, uid) == "none"


@pytest.mark.parametrize(
    "patch",
    [{"id_number": "123"}, {"id_number": "7012345678a"}, {"id_type": "PASSPORT"}, {"selfie_image": "short"},
     {"selfie_image": "not base64!!" * 20}],
)
def test_invalid_input_is_422(api, patch):
    client, use = api
    use(FakeDojah())
    assert client.post("/kyc/verify", json={**BODY, **patch}, headers=auth(uuid.uuid4())).status_code == 422


def test_data_uri_prefix_is_accepted(api):
    client, use = api
    use(FakeDojah())
    body = {**BODY, "selfie_image": "data:image/jpeg;base64," + SELFIE}
    assert client.post("/kyc/verify", json=body, headers=auth(uuid.uuid4())).status_code == 200


def test_already_verified_is_409(api):
    client, use = api
    uid = uuid.uuid4()
    use(FakeDojah())
    client.post("/kyc/verify", json=BODY, headers=auth(uid))
    assert client.post("/kyc/verify", json=BODY, headers=auth(uid)).status_code == 409


def test_attempts_are_capped_per_day(api, monkeypatch):
    client, use = api
    monkeypatch.setattr(settings, "kyc_max_attempts_per_day", 2)
    uid = uuid.uuid4()
    use(FakeDojah(match=False))
    assert client.post("/kyc/verify", json=BODY, headers=auth(uid)).status_code == 200
    assert client.post("/kyc/verify", json=BODY, headers=auth(uid)).status_code == 200
    assert client.post("/kyc/verify", json=BODY, headers=auth(uid)).status_code == 429


def test_requires_login(api):
    client, use = api
    use(FakeDojah())
    assert client.post("/kyc/verify", json=BODY).status_code == 401
