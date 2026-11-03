from typing import List, Optional

from pydantic import BaseModel


class QualityCheck(BaseModel):
    passed: bool
    reason: Optional[str] = None


class AntiSpoofCheck(BaseModel):
    score: Optional[float] = None


class LivenessChecks(BaseModel):
    quality: QualityCheck
    anti_spoof: AntiSpoofCheck


class LivenessResult(BaseModel):
    is_live: bool
    score: Optional[float]  # live probability 0-1; None when the model could not run
    mode: str  # "report" | "enforce"
    reason: Optional[str] = None  # first failed check, see docs/video-analysis/07-face-liveness.md
    checks: LivenessChecks


class RegisterResponse(BaseModel):
    message: str
    user_id: str
    embedding: List[float]
    liveness: Optional[LivenessResult] = None  # null when LIVENESS_MODE=off
    liveness_token_verified: Optional[bool] = None  # v2: true (face from a liveness scan); v1: null


class VerifyResponse(BaseModel):
    user_id: Optional[str]
    score: float
    match: bool
    liveness: Optional[LivenessResult] = None  # null when LIVENESS_MODE=off
    reason: Optional[str] = None  # "liveness_failed" when enforce mode rejects the face
    liveness_token_verified: Optional[bool] = None  # v2: true (face from a liveness scan); v1: null
