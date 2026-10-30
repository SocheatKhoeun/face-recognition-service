import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_active_liveness, get_face_service, verify_api_key
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.infrastructure.liveness_session_store import InMemorySessionStore
from app.usecases.active_liveness import BLINK, SMILE, TURN_LEFT
from app.usecases.user import FaceService
from tests.test_usecases.test_active_liveness import FakeAnalyzer, action_clip, clip, service, still

ALICE = json.dumps([1.0, 0.0, 0.0])
BOB = json.dumps([0.0, 1.0, 0.0])
ORDER = (TURN_LEFT, SMILE, BLINK)
CLIP = ("clip.mp4", b"\x00\x00\x00\x18ftypmp42", "video/mp4")


@pytest.fixture
def make_client(user_repo, face_index, embedder, liveness_detector):
    def _make(clips, require_token=False):
        svc = service(InMemorySessionStore(), FakeAnalyzer(clips), liveness_detector, challenge=ORDER)
        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(api_router, prefix="/api/v1")
        app.dependency_overrides[verify_api_key] = lambda: None
        app.dependency_overrides[get_active_liveness] = lambda: svc
        app.dependency_overrides[get_face_service] = lambda: FaceService(
            user_repo, face_index, embedder, 0.6, tokens=svc, require_token=require_token
        )
        client = TestClient(app)
        client.post("/api/v1/embed", data={"user_id": "alice"}, files={"file": ("a.json", ALICE, "application/json")})
        return client

    return _make


GOOD = [clip(action_clip(a)) for a in ORDER]


def run_scan(client):
    s = client.post("/api/v1/liveness/sessions")
    assert s.status_code == 201
    body = s.json()
    assert (body["step"], body["total_steps"], body["action"]) == (1, 3, TURN_LEFT)
    sid = body["session_id"]
    results = []
    while True:
        r = client.post(f"/api/v1/liveness/sessions/{sid}", files={"file": CLIP})
        assert r.status_code == 200
        results.append(r.json())
        if r.json()["completed"]:
            return results


def verify(client, token=None, file=ALICE, user_id="alice"):
    data = {"user_id": user_id}
    if token:
        data["liveness_token"] = token
    return client.post("/api/v1/verify", data=data, files={"file": ("v.json", file, "application/json")})


def test_step_by_step_then_verify(make_client):
    client = make_client(GOOD)

    results = run_scan(client)

    assert [r["action"] for r in results] == list(ORDER)
    assert [r["next_action"] for r in results] == [SMILE, BLINK, None]
    token = results[-1]["liveness_token"]
    assert results[-1]["is_live"] is True and token
    r = verify(client, token)
    assert r.status_code == 200
    assert r.json()["match"] is True and r.json()["liveness_token_verified"] is True


def test_failed_step_offers_retry_then_ends(make_client):
    client = make_client([clip(still(20)), clip(still(20))])

    results = run_scan(client)

    assert results[0]["passed"] is False and results[0]["reason"] == "action_not_detected"
    assert (results[0]["next_action"], results[0]["attempts_left"]) == (TURN_LEFT, 1)
    assert results[-1]["completed"] is True and results[-1]["is_live"] is False
    assert results[-1]["check"]["passes_when"] == "above"


def test_reused_token_is_401(make_client):
    client = make_client(GOOD)
    token = run_scan(client)[-1]["liveness_token"]
    verify(client, token)

    r = verify(client, token)

    assert r.status_code == 401 and r.json()["reason"] == "token_invalid_or_expired"


def test_token_used_with_another_face_is_401(make_client):
    client = make_client(GOOD)
    token = run_scan(client)[-1]["liveness_token"]

    r = verify(client, token, file=BOB)

    assert r.status_code == 401 and r.json()["reason"] == "face_mismatch"


def test_verify_without_token_still_works_by_default(make_client):
    r = verify(make_client(GOOD))
    assert r.status_code == 200 and r.json()["liveness_token_verified"] is None


def test_require_token(make_client):
    client = make_client(GOOD, require_token=True)

    r = verify(client)
    assert r.status_code == 401 and r.json()["reason"] == "token_required"
    assert verify(client, run_scan(client)[-1]["liveness_token"]).status_code == 200


def test_unknown_session_is_404(make_client):
    r = make_client(GOOD).post("/api/v1/liveness/sessions/nope", files={"file": CLIP})
    assert r.status_code == 404


def test_clip_too_large_is_413(make_client, monkeypatch):
    client = make_client(GOOD)
    monkeypatch.setattr(settings, "LIVENESS_CLIP_MAX_MB", 0)
    sid = client.post("/api/v1/liveness/sessions").json()["session_id"]

    r = client.post(f"/api/v1/liveness/sessions/{sid}", files={"file": CLIP})

    assert r.status_code == 413
