import json
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.dependencies import get_embedder, get_face_index
from app.api.v1.router import api_router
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
    index = get_face_index()

    db = SessionLocal()
    try:
        users = SqlAlchemyUserRepository(db).list_all()
        index.rebuild((u.id, json.loads(u.embedding)) for u in users)
    finally:
        db.close()

    yield


app = FastAPI(title="Face Service", lifespan=lifespan)
register_exception_handlers(app)
app.include_router(api_router, prefix="/api/v1")
