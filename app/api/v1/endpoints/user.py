from typing import Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.api.dependencies import get_face_service
from app.domain.schemas.user import RegisterResponse, VerifyResponse
from app.usecases.user import FaceService

router = APIRouter(tags=["Face"])

@router.post("/embed", response_model=RegisterResponse, summary="Register or update a face")
async def register(
    user_id: str = Form(..., description="Your user ID (max 50 characters)"),
    file: UploadFile = File(..., description="Face photo (JPEG / PNG)"),
    service: FaceService = Depends(get_face_service),
):
    """Saves the face for `user_id`; an existing `user_id` gets its face replaced."""
    return service.register(user_id, await file.read())


@router.post("/verify", response_model=VerifyResponse, summary="Verify a face")
async def verify(
    file: UploadFile = File(..., description="Face photo (JPEG / PNG)"),
    user_id: Optional[str] = Form(None, description="Set for 1:1 (is this the user?); omit for 1:N"),
    service: FaceService = Depends(get_face_service),
):
    """1:1 with `user_id`, otherwise 1:N search over all registered faces."""
    return service.verify(await file.read(), user_id)
