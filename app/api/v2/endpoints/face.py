"""v2 face endpoints: the face comes from a passed liveness scan (liveness_token), no photo upload."""

from typing import Optional

from fastapi import APIRouter, Depends, Form

from app.api.dependencies import get_face_service
from app.domain.schemas.user import RegisterResponse, VerifyResponse
from app.usecases.user import FaceService

router = APIRouter(tags=["Face v2"])

_TOKEN_HELP = "From a passed liveness scan (`POST /api/v1/liveness/sessions`); single use"


@router.post("/embed", response_model=RegisterResponse, summary="Register or update a face")
def register(
    user_id: str = Form(..., description="Your user ID (max 50 characters)"),
    liveness_token: str = Form(..., description=_TOKEN_HELP),
    service: FaceService = Depends(get_face_service),
):
    """Saves the face captured during the liveness scan for `user_id` — no photo upload.
    An existing `user_id` gets its face replaced."""
    return service.register_from_token(user_id, liveness_token)


@router.post("/verify", response_model=VerifyResponse, summary="Verify a face")
def verify(
    liveness_token: str = Form(..., description=_TOKEN_HELP),
    user_id: Optional[str] = Form(None, description="Set for 1:1 (is this the user?); omit for 1:N"),
    service: FaceService = Depends(get_face_service),
):
    """Verifies the face captured during the liveness scan — no photo upload.
    1:1 with `user_id`, otherwise 1:N search over all registered faces."""
    return service.verify_from_token(liveness_token, user_id)
