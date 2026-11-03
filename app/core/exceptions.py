from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class DomainError(Exception):
    """Base class for expected business errors mapped to HTTP responses."""

    status_code: int = 400
    detail: str = "Domain error"
    reason: Optional[str] = None  # machine-readable cause, returned next to `detail`

    def __init__(self, detail: Optional[str] = None, reason: Optional[str] = None):
        if detail is not None:
            self.detail = detail
        if reason is not None:
            self.reason = reason
        super().__init__(self.detail)


class NoFaceDetected(DomainError):
    status_code = 400
    detail = "No face detected"


class NoUsersRegistered(DomainError):
    status_code = 400
    detail = "No users found"


class UserNotFound(DomainError):
    status_code = 404
    detail = "User not found"


class PoorImageQuality(DomainError):
    status_code = 422
    detail = "Image quality too low for a liveness check; retake the photo"


class LivenessCheckFailed(DomainError):
    status_code = 422
    detail = "Liveness check failed"


class LivenessSessionNotFound(DomainError):
    status_code = 404
    detail = "Liveness session not found, expired or already used"


class InvalidClip(DomainError):
    status_code = 400
    detail = "Clip could not be decoded"


class ClipTooLarge(DomainError):
    status_code = 413
    detail = "Clip is too large"


class InvalidLivenessToken(DomainError):
    status_code = 401
    detail = "Invalid liveness token"


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _handle_domain_error(request: Request, exc: DomainError):
        content = {"detail": exc.detail}
        if exc.reason is not None:
            content["reason"] = exc.reason
        return JSONResponse(status_code=exc.status_code, content=content)
