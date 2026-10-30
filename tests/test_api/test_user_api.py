import json

from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_embedder,
    get_face_index,
    get_face_service,
    verify_api_key,
)
from app.usecases.user import FaceService


def build_client(user_repo, face_index, embedder):
    # Build the app without the heavy lifespan (no DB / no model download).
    from fastapi import FastAPI

    from app.api.v1.router import api_router
    from app.core.exceptions import register_exception_handlers

    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(api_router, prefix="/api/v1")

    def _service():
        return FaceService(user_repo, face_index, embedder, threshold=0.6)

    app.dependency_overrides[get_face_service] = _service
    app.dependency_overrides[get_face_index] = lambda: face_index
    app.dependency_overrides[get_embedder] = lambda: embedder
    app.dependency_overrides[verify_api_key] = lambda: None
    return TestClient(app)


def test_register_and_verify_flow(user_repo, face_index, embedder):
    client = build_client(user_repo, face_index, embedder)
    emb = json.dumps([1.0, 0.0, 0.0])

    r = client.post(
        "/api/v1/embed",
        data={"user_id": "alice"},
        files={"file": ("v.json", emb, "application/json")},
    )
    assert r.status_code == 200
    assert r.json()["message"] == "User registered"

    r = client.post(
        "/api/v1/verify",
        files={"file": ("v.json", emb, "application/json")},
    )
    body = r.json()
    assert r.status_code == 200
    assert body["match"] is True
    assert body["user_id"] == "alice"


def test_verify_against_specific_user_id(user_repo, face_index, embedder):
    client = build_client(user_repo, face_index, embedder)
    emb = json.dumps([1.0, 0.0, 0.0])

    client.post(
        "/api/v1/embed",
        data={"user_id": "alice"},
        files={"file": ("v.json", emb, "application/json")},
    )

    r = client.post(
        "/api/v1/verify",
        data={"user_id": "alice"},
        files={"file": ("v.json", emb, "application/json")},
    )
    body = r.json()
    assert r.status_code == 200
    assert body["match"] is True
    assert body["user_id"] == "alice"


def test_verify_against_unknown_user_id_returns_404(user_repo, face_index, embedder):
    client = build_client(user_repo, face_index, embedder)
    emb = json.dumps([1.0, 0.0, 0.0])

    r = client.post(
        "/api/v1/verify",
        data={"user_id": "ghost"},
        files={"file": ("v.json", emb, "application/json")},
    )
    assert r.status_code == 404


# --- liveness modes ---------------------------------------------------------------

import pytest  # noqa: E402

from tests.conftest import StubLivenessChecker  # noqa: E402


def build_liveness_client(user_repo, face_index, embedder, checker):
    client = build_client(user_repo, face_index, embedder)
    client.app.dependency_overrides[get_face_service] = lambda: FaceService(
        user_repo, face_index, embedder, threshold=0.6, liveness=checker
    )
    return client


def post(client, path, user_id=None):
    data = {"user_id": user_id} if user_id else {}
    return client.post(
        path, data=data, files={"file": ("v.json", json.dumps([1.0, 0.0, 0.0]), "application/json")}
    )


def test_liveness_off_response_has_null_liveness(user_repo, face_index, embedder):
    client = build_client(user_repo, face_index, embedder)

    assert post(client, "/api/v1/embed", "alice").json()["liveness"] is None
    body = post(client, "/api/v1/verify").json()
    assert body["liveness"] is None
    assert body["reason"] is None


def test_liveness_report_mode_adds_object_without_blocking(user_repo, face_index, embedder):
    spoof = StubLivenessChecker(mode="report", is_live=False, reason="spoof_detected", score=0.1)
    client = build_liveness_client(user_repo, face_index, embedder, spoof)

    assert post(client, "/api/v1/embed", "alice").status_code == 200
    body = post(client, "/api/v1/verify").json()

    assert body["match"] is True
    assert body["user_id"] == "alice"
    assert body["liveness"] == {
        "is_live": False,
        "score": 0.1,
        "mode": "report",
        "reason": "spoof_detected",
        "checks": {"quality": {"passed": True, "reason": None}, "anti_spoof": {"score": 0.1}},
    }


def test_liveness_enforce_verify_returns_no_match(user_repo, face_index, embedder):
    post(build_client(user_repo, face_index, embedder), "/api/v1/embed", "alice")
    spoof = StubLivenessChecker(mode="enforce", is_live=False, reason="spoof_detected", score=0.1)
    client = build_liveness_client(user_repo, face_index, embedder, spoof)

    r = post(client, "/api/v1/verify", "alice")

    assert r.status_code == 200
    assert r.json()["match"] is False
    assert r.json()["reason"] == "liveness_failed"
    assert r.json()["score"] == 0.0


@pytest.mark.parametrize(
    "reason, detail_word",
    [("spoof_detected", "Liveness"), ("too_blurry", "quality")],
)
def test_liveness_enforce_embed_returns_422(user_repo, face_index, embedder, reason, detail_word):
    checker = StubLivenessChecker(mode="enforce", is_live=False, reason=reason, score=0.1)
    client = build_liveness_client(user_repo, face_index, embedder, checker)

    r = post(client, "/api/v1/embed", "alice")

    assert r.status_code == 422
    assert r.json()["reason"] == reason
    assert detail_word in r.json()["detail"]
    assert user_repo.get("alice") is None
