from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class DomainError(Exception):
    """Base class for expected business errors mapped to HTTP responses."""

    status_code: int = 400
    detail: str = "Domain error"

    def __init__(self, detail: Optional[str] = None):
        if detail is not None:
            self.detail = detail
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


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _handle_domain_error(request: Request, exc: DomainError):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
        )
