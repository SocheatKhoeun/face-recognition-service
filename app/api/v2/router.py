from fastapi import APIRouter, Depends

from app.api.dependencies import verify_api_key
from app.api.v2.endpoints import face
from app.core.config import settings

api_router = APIRouter(dependencies=[Depends(verify_api_key)])
if settings.LIVENESS_ACTIVE_ENABLED:  # v2 needs liveness tokens
    api_router.include_router(face.router)
