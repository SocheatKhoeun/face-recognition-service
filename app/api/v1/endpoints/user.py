from typing import Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.api.dependencies import get_face_service
from app.domain.schemas.user import RegisterResponse, VerifyResponse
from app.usecases.user import FaceService

router = APIRouter(tags=["face"])


@router.post("/embed", response_model=RegisterResponse)
async def register(
    user_id: str = Form(...),
    file: UploadFile = File(...),
    liveness_token: Optional[str] = Form(None),
    service: FaceService = Depends(get_face_service),
):
    return service.register(user_id, await file.read(), liveness_token)


@router.post("/verify", response_model=VerifyResponse)
async def verify(
    file: UploadFile = File(...),
    user_id: Optional[str] = Form(None),
    liveness_token: Optional[str] = Form(None),
    service: FaceService = Depends(get_face_service),
):
    return service.verify(await file.read(), user_id, liveness_token)
