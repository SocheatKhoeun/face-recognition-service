import secrets
from functools import lru_cache
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader
from sqlalchemy.orm import Session

from app.core.config import settings
from app.infrastructure.database import get_db
from app.infrastructure.insightface_embedder import InsightFaceEmbedder
from app.infrastructure.repositories.faiss_face_index import FaissFaceIndex
from app.infrastructure.repositories.sqlalchemy_user_repository import (
    SqlAlchemyUserRepository,
)
from app.interfaces.embedder import FaceEmbedder
from app.interfaces.liveness_detector import LivenessDetector
from app.interfaces.repositories.face_index import FaceIndexRepository
from app.usecases.active_liveness import ActionThresholds, ActiveLivenessService
from app.usecases.liveness import LivenessChecker
from app.usecases.user import FaceService

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_api_key(api_key: str = Depends(_api_key_header)) -> None:
    if not api_key or not secrets.compare_digest(api_key, settings.API_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
        )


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
        providers=settings.onnx_providers,
    )


@lru_cache
def get_liveness_detector() -> LivenessDetector:
    from app.infrastructure.insightface_liveness_detector import InsightFaceLivenessDetector

    return InsightFaceLivenessDetector(providers=settings.onnx_providers)


def get_liveness_checker() -> Optional[LivenessChecker]:
    if settings.LIVENESS_MODE == "off":
        return None
    return LivenessChecker(
        detector=get_liveness_detector(),
        mode=settings.LIVENESS_MODE,
        threshold=settings.LIVENESS_THRESHOLD,
        min_face_px=settings.LIVENESS_MIN_FACE_PX,
        min_sharpness=settings.LIVENESS_MIN_SHARPNESS,
        max_yaw=settings.LIVENESS_MAX_YAW,
    )



@lru_cache
def get_active_liveness() -> Optional[ActiveLivenessService]:
    if not settings.LIVENESS_ACTIVE_ENABLED:
        return None
    from app.infrastructure.insightface_clip_analyzer import InsightFaceClipAnalyzer
    from app.infrastructure.liveness_session_store import (
        InMemorySessionStore,
        RedisSessionStore,
    )

    if settings.LIVENESS_SESSION_STORE == "redis":
        store = RedisSessionStore.from_url(settings.redis_url)
    else:
        store = InMemorySessionStore()
    return ActiveLivenessService(
        store=store,
        analyzer=InsightFaceClipAnalyzer(settings.MODEL_NAME, providers=settings.onnx_providers),
        passive=get_liveness_detector(),
        threshold=settings.LIVENESS_THRESHOLD,
        face_match_threshold=settings.MATCH_THRESHOLD,
        actions=settings.liveness_challenge_actions,
        challenge_count=settings.LIVENESS_CHALLENGE_COUNT,
        max_attempts=settings.LIVENESS_STEP_MAX_ATTEMPTS,
        session_ttl_sec=settings.LIVENESS_SESSION_TTL_SEC,
        token_ttl_sec=settings.LIVENESS_TOKEN_TTL_SEC,
        sample_fps=settings.LIVENESS_CLIP_FPS,
        max_clip_ms=int(settings.LIVENESS_CLIP_MAX_SEC * 1000),
        thresholds=ActionThresholds(
            turn_yaw=settings.LIVENESS_TURN_YAW,
            look_up=settings.LIVENESS_LOOK_UP,
            smile=settings.LIVENESS_SMILE,
        ),
        mirrored=settings.LIVENESS_VIDEO_MIRRORED,
    )


# Request-scoped: a new repository bound to the request's DB session.
def get_user_repository(db: Session = Depends(get_db)) -> SqlAlchemyUserRepository:
    return SqlAlchemyUserRepository(db)


def get_face_service(
    users: SqlAlchemyUserRepository = Depends(get_user_repository),
    index: FaceIndexRepository = Depends(get_face_index),
    embedder: FaceEmbedder = Depends(get_embedder),
    liveness: Optional[LivenessChecker] = Depends(get_liveness_checker),
    tokens: Optional[ActiveLivenessService] = Depends(get_active_liveness),
) -> FaceService:
    return FaceService(
        users=users,
        index=index,
        embedder=embedder,
        threshold=settings.MATCH_THRESHOLD,
        liveness=liveness,
        tokens=tokens,
        require_token_verify=settings.LIVENESS_REQUIRE_TOKEN_VERIFY,
        require_token_embed=settings.LIVENESS_REQUIRE_TOKEN_EMBED,
    )
