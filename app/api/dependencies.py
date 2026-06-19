from functools import lru_cache

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.infrastructure.database import get_db
from app.infrastructure.insightface_embedder import InsightFaceEmbedder
from app.infrastructure.repositories.faiss_face_index import FaissFaceIndex
from app.infrastructure.repositories.sqlalchemy_user_repository import (
    SqlAlchemyUserRepository,
)
from app.interfaces.embedder import FaceEmbedder
from app.interfaces.repositories.face_index import FaceIndexRepository
from app.usecases.user import FaceService


# Singletons: the FAISS index and the loaded model are shared across requests.
@lru_cache
def get_face_index() -> FaceIndexRepository:
    return FaissFaceIndex(dim=settings.EMBEDDING_DIM)


@lru_cache
def get_embedder() -> FaceEmbedder:
    return InsightFaceEmbedder(
        model_name=settings.MODEL_NAME,
        det_size=settings.DET_SIZE,
        ctx_id=settings.CTX_ID,
    )


# Request-scoped: a new repository bound to the request's DB session.
def get_user_repository(db: Session = Depends(get_db)) -> SqlAlchemyUserRepository:
    return SqlAlchemyUserRepository(db)


def get_face_service(
    users: SqlAlchemyUserRepository = Depends(get_user_repository),
    index: FaceIndexRepository = Depends(get_face_index),
    embedder: FaceEmbedder = Depends(get_embedder),
) -> FaceService:
    return FaceService(
        users=users,
        index=index,
        embedder=embedder,
        threshold=settings.MATCH_THRESHOLD,
    )
