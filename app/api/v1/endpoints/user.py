from typing import Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.api.dependencies import get_face_service
from app.domain.schemas.user import RegisterResponse, VerifyResponse
from app.usecases.user import FaceService

router = APIRouter(tags=["Face"])

_TOKEN_HELP = "From a passed liveness scan; single use, same face as the photo."


@router.post("/embed", response_model=RegisterResponse, summary="Register or update a face")
async def register(
    user_id: str = Form(..., description="Your user ID (max 50 characters)"),
    file: UploadFile = File(..., description="Face photo (JPEG / PNG)"),
    liveness_token: Optional[str] = Form(None, description=_TOKEN_HELP),
    service: FaceService = Depends(get_face_service),
):
    """Saves the face for `user_id`; an existing `user_id` gets its face replaced."""
    return service.register(user_id, await file.read(), liveness_token)


@router.post("/verify", response_model=VerifyResponse, summary="Verify a face")
async def verify(
    file: UploadFile = File(..., description="Face photo (JPEG / PNG)"),
    user_id: Optional[str] = Form(None, description="Set for 1:1 (is this the user?); omit for 1:N"),
    liveness_token: Optional[str] = Form(None, description=_TOKEN_HELP),
    service: FaceService = Depends(get_face_service),
):
    """1:1 with `user_id`, otherwise 1:N search over all registered faces."""
    return service.verify(await file.read(), user_id, liveness_token)
