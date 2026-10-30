import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile, status

from app.api.dependencies import get_active_liveness
from app.core.config import settings
from app.core.exceptions import ClipTooLarge
from app.domain.schemas.liveness import LivenessSessionResponse, LivenessStepResult
from app.usecases.active_liveness import ActiveLivenessService

router = APIRouter(prefix="/liveness", tags=["liveness"])

_READ_CHUNK = 1024 * 1024


def _suffix(head: bytes) -> str:
    """Container hint for the decoder; the client's filename is never used."""
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return ".webm"
    return ".mp4"


@router.post(
    "/sessions",
    response_model=LivenessSessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start an active liveness check",
)
def create_session(service: ActiveLivenessService = Depends(get_active_liveness)):
    """Starts a session and reveals only the **first** action. Record a short selfie clip
    (start facing the camera, then do the action) and upload it to
    `POST /liveness/sessions/{session_id}`. Each step result reveals the next action."""
    return service.create_session()


@router.post(
    "/sessions/{session_id}",
    response_model=LivenessStepResult,
    summary="Upload the clip for the current action",
)
async def submit_clip(
    session_id: str,
    file: UploadFile = File(..., description="Selfie clip (mp4 / mov / webm)"),
    service: ActiveLivenessService = Depends(get_active_liveness),
):
    """Checks the current action. Passed → `next_action` (or, after the last step,
    `liveness_token` for `POST /verify`). Failed → the same action again while
    `attempts_left` > 0; otherwise the session ends (`completed: true`, `is_live: false`)."""
    max_bytes = settings.LIVENESS_CLIP_MAX_MB * 1024 * 1024
    first = await file.read(_READ_CHUNK)
    with tempfile.NamedTemporaryFile(suffix=_suffix(first)) as tmp:
        size = 0
        chunk = first
        while chunk:
            size += len(chunk)
            if size > max_bytes:
                raise ClipTooLarge()
            tmp.write(chunk)
            chunk = await file.read(_READ_CHUNK)
        tmp.flush()
        return service.submit_step(session_id, Path(tmp.name))
