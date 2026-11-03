import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_active_liveness, get_face_service, verify_api_key
from app.api.v1.router import api_router
from app.api.v2.endpoints import face as face_v2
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
    def _make(clips):
        svc = service(InMemorySessionStore(), FakeAnalyzer(clips), liveness_detector, challenge=ORDER)
        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(api_router, prefix="/api/v1")
        app.include_router(face_v2.router, prefix="/api/v2")
        app.dependency_overrides[verify_api_key] = lambda: None
        app.dependency_overrides[get_active_liveness] = lambda: svc
        app.dependency_overrides[get_face_service] = lambda: FaceService(
            user_repo, face_index, embedder, 0.6, tokens=svc
        )
        # alice is already registered
        FaceService(user_repo, face_index, embedder, 0.6).register("alice", ALICE.encode())
        return TestClient(app)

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


def verify(client, file=ALICE, user_id="alice"):
    return client.post("/api/v1/verify", data={"user_id": user_id}, files={"file": ("v.json", file, "application/json")})


def test_step_by_step_then_verify(make_client):
    client = make_client(GOOD)

    results = run_scan(client)

    assert [r["action"] for r in results] == list(ORDER)
    assert [r["next_action"] for r in results] == [SMILE, BLINK, None]
    token = results[-1]["liveness_token"]
    assert results[-1]["is_live"] is True and token
    r = verify_from_scan(client, token, user_id="alice")
    assert r.status_code == 200
    assert r.json()["match"] is True and r.json()["liveness_token_verified"] is True


def test_failed_step_offers_retry_then_ends(make_client):
    client = make_client([clip(still(20)), clip(still(20))])

    results = run_scan(client)

    assert results[0]["passed"] is False and results[0]["reason"] == "action_not_detected"
    assert (results[0]["next_action"], results[0]["attempts_left"]) == (TURN_LEFT, 1)
    assert results[-1]["completed"] is True and results[-1]["is_live"] is False
    assert results[-1]["check"]["passes_when"] == "above"


def test_unknown_session_is_404(make_client):
    r = make_client(GOOD).post("/api/v1/liveness/sessions/nope", files={"file": CLIP})
    assert r.status_code == 404


def test_clip_too_large_is_413(make_client, monkeypatch):
    client = make_client(GOOD)
    monkeypatch.setattr(settings, "LIVENESS_CLIP_MAX_MB", 0)
    sid = client.post("/api/v1/liveness/sessions").json()["session_id"]

    r = client.post(f"/api/v1/liveness/sessions/{sid}", files={"file": CLIP})

    assert r.status_code == 413


# --- v1 /embed and /verify: photo only, no liveness_token -----------------------------


def test_v1_ignores_liveness_token_field(make_client, user_repo):
    client = make_client(GOOD)
    token = run_scan(client)[-1]["liveness_token"]
    files = {"file": ("e.json", BOB, "application/json")}

    r = client.post("/api/v1/embed", data={"user_id": "bob", "liveness_token": token}, files=files)

    assert r.status_code == 200 and r.json()["liveness_token_verified"] is None
    assert user_repo.get("bob") is not None
    assert verify(client).json()["liveness_token_verified"] is None
    # the token was not spent by v1: it still works on v2
    assert verify_from_scan(client, token, user_id="alice").status_code == 200


# --- v2 /embed (token only, no photo) ------------------------------------------------


def embed_from_scan(client, token, user_id="carol"):
    return client.post("/api/v2/embed", data={"user_id": user_id, "liveness_token": token})


def test_embed_from_scan_registers_without_photo(make_client, user_repo):
    client = make_client(GOOD)
    token = run_scan(client)[-1]["liveness_token"]  # scan of alice's face

    r = embed_from_scan(client, token)

    assert r.status_code == 200
    body = r.json()
    assert body["message"] == "User registered" and body["liveness_token_verified"] is True
    assert user_repo.get("carol") is not None
    # the saved face is the scanned one: a photo of that face now matches carol
    assert verify(client, user_id="carol").json()["match"] is True


def test_embed_from_scan_updates_existing_user(make_client, user_repo):
    client = make_client(GOOD)
    user_repo.store["alice"].embedding = BOB  # alice's stored face is someone else
    token = run_scan(client)[-1]["liveness_token"]

    r = embed_from_scan(client, token, user_id="alice")

    assert r.status_code == 200 and r.json()["message"] == "User face updated"
    assert json.loads(user_repo.get("alice").embedding) == json.loads(ALICE)


def test_embed_from_scan_token_is_single_use(make_client, user_repo):
    client = make_client(GOOD)
    token = run_scan(client)[-1]["liveness_token"]
    assert embed_from_scan(client, token).status_code == 200

    r = embed_from_scan(client, token, user_id="dave")

    assert r.status_code == 401 and r.json()["reason"] == "token_invalid_or_expired"
    assert user_repo.get("dave") is None


def test_embed_from_scan_rejects_unknown_token(make_client, user_repo):
    r = embed_from_scan(make_client(GOOD), "nope")

    assert r.status_code == 401 and r.json()["reason"] == "token_invalid_or_expired"
    assert user_repo.get("carol") is None


def test_embed_from_scan_needs_both_fields(make_client):
    client = make_client(GOOD)
    assert client.post("/api/v2/embed", data={"user_id": "carol"}).status_code == 422
    assert client.post("/api/v2/embed", data={"liveness_token": "x"}).status_code == 422


# --- v2 /verify (token only, no photo) -----------------------------------------------


def verify_from_scan(client, token, user_id=None):
    data = {"liveness_token": token}
    if user_id:
        data["user_id"] = user_id
    return client.post("/api/v2/verify", data=data)


def test_verify_from_scan_one_to_one(make_client):
    client = make_client(GOOD)
    token = run_scan(client)[-1]["liveness_token"]  # scan of alice's face

    r = verify_from_scan(client, token, user_id="alice")

    assert r.status_code == 200
    body = r.json()
    assert body["match"] is True and body["user_id"] == "alice"
    assert body["liveness_token_verified"] is True


def test_verify_from_scan_one_to_n(make_client):
    client = make_client(GOOD)
    token = run_scan(client)[-1]["liveness_token"]

    r = verify_from_scan(client, token)

    assert r.status_code == 200 and r.json()["match"] is True and r.json()["user_id"] == "alice"


def test_verify_from_scan_other_user_no_match(make_client, user_repo):
    client = make_client(GOOD)
    user_repo.add("bob", BOB)
    token = run_scan(client)[-1]["liveness_token"]  # alice's face

    r = verify_from_scan(client, token, user_id="bob")

    assert r.status_code == 200 and r.json()["match"] is False and r.json()["user_id"] is None


def test_verify_from_scan_token_is_single_use(make_client):
    client = make_client(GOOD)
    token = run_scan(client)[-1]["liveness_token"]
    assert verify_from_scan(client, token, user_id="alice").status_code == 200

    r = verify_from_scan(client, token, user_id="alice")

    assert r.status_code == 401 and r.json()["reason"] == "token_invalid_or_expired"


def test_verify_from_scan_unknown_user_keeps_token(make_client):
    client = make_client(GOOD)
    token = run_scan(client)[-1]["liveness_token"]

    assert verify_from_scan(client, token, user_id="nobody").status_code == 404
    assert verify_from_scan(client, token, user_id="alice").status_code == 200


def test_verify_from_scan_needs_token(make_client):
    r = make_client(GOOD).post("/api/v2/verify", data={"user_id": "alice"})
    assert r.status_code == 422
