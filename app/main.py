import json
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.dependencies import (
    get_active_liveness,
    get_embedder,
    get_face_index,
    get_liveness_checker,
)
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.domain.models.user import User  # noqa: F401  (registers the table on Base)
from app.infrastructure.database import Base, SessionLocal, engine
from app.infrastructure.repositories.sqlalchemy_user_repository import (
    SqlAlchemyUserRepository,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure the table exists, then load existing faces into the FAISS index.
    Base.metadata.create_all(bind=engine)

    get_embedder()  # warm up the model once at startup
    get_liveness_checker()  # loads (and on first run downloads) the liveness model unless off
    get_active_liveness()  # clip analyzer for /liveness/sessions, if enabled
    index = get_face_index()

    db = SessionLocal()
    try:
        users = SqlAlchemyUserRepository(db).list_all()
        index.rebuild((u.id, json.loads(u.embedding)) for u in users)
    finally:
        db.close()

    yield


_docs = settings.API_DOCS_ENABLED
app = FastAPI(
    title="Face & Liveness API",
    version="1.0.0",
    description=(
        "Face registration and verification with liveness (anti-spoofing).\n\n"
        "All endpoints need the `X-API-Key` header — use **Authorize** to set it."
    ),
    openapi_tags=[
        {"name": "Face", "description": "Register and verify faces. Passive liveness runs on every call."},
        {
            "name": "Liveness",
            "description": "Active liveness scan: one action per step, ends with a single-use "
            "`liveness_token` for `/embed` and `/verify`.",
        },
    ],
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
    lifespan=lifespan,
)
if settings.cors_allow_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allow_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["X-API-Key", "Content-Type"],
    )
register_exception_handlers(app)
app.include_router(api_router, prefix="/api/v1")
