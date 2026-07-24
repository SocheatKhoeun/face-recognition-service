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
        "/api/v1/register",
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
        "/api/v1/register",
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
