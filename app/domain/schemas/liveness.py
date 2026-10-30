from typing import Literal, Optional

from pydantic import BaseModel


class LivenessSessionResponse(BaseModel):
    session_id: str
    step: int  # 1-based
    total_steps: int
    action: str  # the first action: blink | turn_left | turn_right | smile | look_up
    expires_in: int  # seconds to finish every step
    clip_max_sec: float  # per step clip; longer clips are cut at this length


class StepCheck(BaseModel):
    """What the server measured for the action, next to what it needs (for tuning)."""

    measured: Optional[float]
    needed: float
    passes_when: Literal["above", "below"]


class LivenessStepResult(BaseModel):
    session_id: str
    step: int  # the step this clip was checked for (1-based)
    total_steps: int
    action: str
    passed: bool
    reason: Optional[str] = None
    at_ms: Optional[int] = None  # when in the clip the action was detected
    check: Optional[StepCheck] = None
    score: Optional[float] = None  # passive anti-spoof (average over all steps once completed)
    frames_analyzed: int
    attempts_left: int  # tries left for the next step shown
    next_step: Optional[int] = None  # what to record next (same step again after a failed try)
    next_action: Optional[str] = None
    completed: bool  # no more steps: either live (token issued) or failed
    is_live: Optional[bool] = None  # set once completed
    liveness_token: Optional[str] = None  # pass to /verify; single use
    token_expires_in: Optional[int] = None
