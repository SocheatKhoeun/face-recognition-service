"""Active liveness: random actions (blink, turn, smile, look up), checked one step at a time.

Flow: create_session() reveals only the first action → client records a short clip of it →
submit_step() checks it and reveals the next action → … → after the last step a single-use
liveness token is issued → /verify consumes it with consume_token().

Only the current action is ever revealed, so a client can't prepare the whole sequence.
"""

import logging
import math
import secrets
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np

from app.core.exceptions import InvalidClip, InvalidLivenessToken, LivenessSessionNotFound
from app.domain.schemas.liveness import LivenessSessionResponse, LivenessStepResult, StepCheck
from app.interfaces.clip_analyzer import ClipDecodeError, ClipFaceAnalyzer, FrameFace, FrameObservation
from app.interfaces.liveness_detector import LivenessDetector
from app.interfaces.liveness_session_store import LivenessSessionStore
from app.usecases.liveness import yaw_from_landmarks

logger = logging.getLogger(__name__)

BLINK = "blink"
TURN_LEFT = "turn_left"
TURN_RIGHT = "turn_right"
SMILE = "smile"
LOOK_UP = "look_up"
SUPPORTED_ACTIONS = (BLINK, TURN_LEFT, TURN_RIGHT, SMILE, LOOK_UP)

# Failure reasons
CLIP_TOO_SHORT = "clip_too_short"
NO_FACE = "no_face"
MULTIPLE_FACES = "multiple_faces"
FACE_NOT_CONTINUOUS = "face_not_continuous"
FACE_CHANGED = "face_changed"
ACTION_NOT_DETECTED = "action_not_detected"
SPOOF_DETECTED = "spoof_detected"
LIVENESS_ERROR = "liveness_error"

# 106-point landmark indices (InsightFace 2d106det)
_EYE_A = slice(33, 43)
_EYE_B = slice(87, 97)
_MOUTH = slice(52, 72)

MIN_FRAMES = 8
MIN_SPAN_MS = 1000
MIN_FACE_COVERAGE = 0.8  # share of sampled frames that must show exactly one face
MIN_TRACK_IOU = 0.3  # consecutive boxes must overlap at least this much
BLINK_CLOSED = 0.6  # eye openness below this x baseline = closed
BLINK_OPEN = 0.85  # ... and back above this x baseline = reopened
BLINK_MAX_MS = 700  # a closed stretch longer than this is not a blink
SUSTAIN_FRAMES = 2  # turn / look up / smile must hold for this many samples
BASELINE_FRAMES = 3  # each clip starts with the face neutral; these frames are the reference
PASSIVE_FRAMES = 3  # frames scored by the anti-spoof model


# --- per-frame measurements -----------------------------------------------------


def _eye_frame(landmarks_106: np.ndarray) -> Tuple[np.ndarray, np.ndarray, float]:
    """Rotation that makes the eye line horizontal, the eye midpoint, and the eye distance."""
    ca, cb = landmarks_106[_EYE_A].mean(axis=0), landmarks_106[_EYE_B].mean(axis=0)
    angle = math.atan2(cb[1] - ca[1], cb[0] - ca[0])
    c, s = math.cos(-angle), math.sin(-angle)
    rot = np.array([[c, -s], [s, c]], dtype="float32")
    return rot, (ca + cb) / 2, float(np.linalg.norm(cb - ca))


def eye_openness(landmarks_106: np.ndarray) -> float:
    """Mean height/width of both eye contours, measured along the eye line. Lower = more closed."""
    rot, _, _ = _eye_frame(landmarks_106)
    ratios = []
    for sl in (_EYE_A, _EYE_B):
        pts = landmarks_106[sl]
        p = (pts - pts.mean(axis=0)) @ rot.T
        width = float(np.ptp(p[:, 0]))
        ratios.append(float(np.ptp(p[:, 1])) / width if width > 0 else 0.0)
    return sum(ratios) / len(ratios)


def mouth_width(landmarks_106: np.ndarray) -> float:
    """Mouth width along the eye line, in eye distances. Grows when smiling."""
    rot, _, eye_dist = _eye_frame(landmarks_106)
    p = landmarks_106[_MOUTH] @ rot.T
    return float(np.ptp(p[:, 0])) / eye_dist if eye_dist > 0 else 0.0


def pitch_ratio(kps: np.ndarray) -> float:
    """Where the nose sits between the eye line (0) and the mouth line (1), measured
    perpendicular to the eye line. ~0.55 facing the camera; smaller when looking up."""
    left_eye, right_eye, nose = kps[0], kps[1], kps[2]
    mouth = (kps[3] + kps[4]) / 2
    eye_mid = (left_eye + right_eye) / 2
    u = right_eye - left_eye
    norm = float(np.linalg.norm(u))
    if norm == 0:
        return 0.0
    down = np.array([-u[1], u[0]]) / norm  # perpendicular to the eye line, pointing to the chin
    span = float(np.dot(mouth - eye_mid, down))
    return float(np.dot(nose - eye_mid, down)) / span if span > 0 else 0.0


def iou(a: Sequence[float], b: Sequence[float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


@dataclass(frozen=True)
class Sample:
    """One sampled frame with a single face; motions are relative to the start of the clip."""

    t_ms: int
    face: FrameFace
    image: np.ndarray
    openness: float
    yaw: float  # positive = person's left (un-mirrored)
    pitch: float  # positive = looking up
    smile: float  # mouth width / mouth width at the start (1.0 = unchanged)


def to_samples(observations: List[FrameObservation], mirrored: bool) -> List[Sample]:
    single = [o for o in observations if len(o.faces) == 1]
    if not single:
        return []
    faces = [o.faces[0] for o in single]
    yaws = [yaw_from_landmarks(f.kps) for f in faces]
    pitches = [pitch_ratio(f.kps) for f in faces]
    mouths = [mouth_width(f.landmarks_106) for f in faces]
    base_yaw = float(np.median(yaws[:BASELINE_FRAMES]))
    base_pitch = float(np.median(pitches[:BASELINE_FRAMES]))
    base_mouth = float(np.median(mouths[:BASELINE_FRAMES])) or 1.0
    sign = -1.0 if mirrored else 1.0
    return [
        Sample(
            t_ms=o.timestamp_ms,
            face=f,
            image=o.image,
            openness=eye_openness(f.landmarks_106),
            yaw=sign * (y - base_yaw),
            pitch=base_pitch - p,
            smile=m / base_mouth,
        )
        for o, f, y, p, m in zip(single, faces, yaws, pitches, mouths)
    ]


# --- action detection -------------------------------------------------------------


@dataclass(frozen=True)
class ActionThresholds:
    turn_yaw: float = 0.2  # nose shift in eye distances (~25°)
    look_up: float = 0.1  # drop of the nose position between eye and mouth line
    smile: float = 1.1  # mouth at least 10 % wider than at the start


def detect_blinks(samples: List[Sample], max_yaw: float) -> List[int]:
    """Times (ms) of blinks: eyes open → closed (briefly) → open, while facing the camera."""
    frontal = [s for s in samples if abs(s.yaw) <= max_yaw]
    if len(frontal) < 3:
        return []
    baseline = float(np.percentile([s.openness for s in frontal], 80))  # eyes are mostly open
    if baseline <= 0:
        return []

    blinks = []
    seen_open = False
    closed_since: Optional[int] = None
    for s in frontal:
        ratio = s.openness / baseline
        if ratio < BLINK_CLOSED:
            if seen_open and closed_since is None:
                closed_since = s.t_ms
        elif ratio > BLINK_OPEN:
            if closed_since is not None and s.t_ms - closed_since <= BLINK_MAX_MS:
                blinks.append((closed_since + s.t_ms) // 2)
            closed_since = None
            seen_open = True
    return blinks


def eye_closed_min(samples: List[Sample], max_yaw: float) -> Optional[float]:
    """Lowest eye openness relative to open eyes, while facing the camera (1.0 = never closed)."""
    frontal = [s.openness for s in samples if abs(s.yaw) <= max_yaw]
    if not frontal:
        return None
    baseline = float(np.percentile(frontal, 80))
    return min(frontal) / baseline if baseline > 0 else None


def detect_sustained(samples: List[Sample], value: Callable[[Sample], float], threshold: float) -> List[int]:
    """Start times (ms) of stretches where value(sample) > threshold for SUSTAIN_FRAMES samples."""
    starts = []
    run: List[int] = []
    for s in samples:
        if value(s) > threshold:
            run.append(s.t_ms)
            if len(run) == SUSTAIN_FRAMES:
                starts.append(run[0])
        else:
            run = []
    return starts


def detect_turns(samples: List[Sample], turn_yaw: float, direction: int) -> List[int]:
    """Head turns; direction +1 = person's left, -1 = person's right."""
    return detect_sustained(samples, lambda s: direction * s.yaw, turn_yaw)


@dataclass(frozen=True)
class ActionCheck:
    detected_at: Optional[int]  # ms into the clip, None if not detected
    measured: Optional[float]
    needed: float
    passes_when: str  # "above" | "below"


def check_action(action: str, samples: List[Sample], th: ActionThresholds) -> ActionCheck:
    frontal = th.turn_yaw / 2

    def sustained(value, threshold):
        times = detect_sustained(samples, value, threshold)
        measured = max((value(s) for s in samples), default=None)
        return ActionCheck(times[0] if times else None, measured, threshold, "above")

    if action == BLINK:
        times = detect_blinks(samples, max_yaw=frontal)
        return ActionCheck(times[0] if times else None, eye_closed_min(samples, frontal), BLINK_CLOSED, "below")
    if action == TURN_LEFT:
        return sustained(lambda s: s.yaw, th.turn_yaw)
    if action == TURN_RIGHT:
        return sustained(lambda s: -s.yaw, th.turn_yaw)
    if action == LOOK_UP:
        return sustained(lambda s: s.pitch if abs(s.yaw) <= frontal else 0.0, th.look_up)
    if action == SMILE:
        return sustained(lambda s: s.smile if abs(s.yaw) <= frontal else 0.0, th.smile)
    raise ValueError(f"Unknown liveness action {action!r}")


# --- service ----------------------------------------------------------------------


@dataclass
class _StepOutcome:
    passed: bool
    reason: Optional[str]
    check: Optional[ActionCheck]
    score: Optional[float]
    embedding: Optional[np.ndarray]
    frames: int


class ActiveLivenessService:
    def __init__(
        self,
        store: LivenessSessionStore,
        analyzer: ClipFaceAnalyzer,
        passive: LivenessDetector,
        threshold: float,
        face_match_threshold: float,
        actions: Sequence[str] = (BLINK, TURN_LEFT, TURN_RIGHT),
        challenge_count: int = 0,  # 0 = every action in `actions`
        max_attempts: int = 2,  # tries per step before the session fails
        session_ttl_sec: int = 180,
        token_ttl_sec: int = 60,
        sample_fps: float = 15.0,
        max_clip_ms: int = 5000,
        thresholds: ActionThresholds = ActionThresholds(),
        mirrored: bool = False,
        clock: Callable[[], float] = time.time,
    ):
        unknown = [a for a in actions if a not in SUPPORTED_ACTIONS]
        if unknown or not actions:
            raise ValueError(
                f"LIVENESS_CHALLENGE_ACTIONS has unknown actions {unknown}; "
                f"supported: {', '.join(SUPPORTED_ACTIONS)}"
            )
        self.store = store
        self.analyzer = analyzer
        self.passive = passive
        self.threshold = threshold
        self.face_match_threshold = face_match_threshold
        self.actions = list(dict.fromkeys(actions))  # unique, keep order
        self.challenge_count = challenge_count
        self.max_attempts = max(1, max_attempts)
        self.session_ttl_sec = session_ttl_sec
        self.token_ttl_sec = token_ttl_sec
        self.sample_fps = sample_fps
        self.max_clip_ms = max_clip_ms
        self.thresholds = thresholds
        self.mirrored = mirrored
        self.clock = clock

    # -- sessions --

    def _random_challenge(self) -> List[str]:
        count = len(self.actions) if self.challenge_count <= 0 else min(self.challenge_count, len(self.actions))
        return secrets.SystemRandom().sample(self.actions, k=count)

    def create_session(self) -> LivenessSessionResponse:
        session_id = uuid.uuid4().hex
        challenge = self._random_challenge()
        session = {
            "challenge": challenge,
            "step": 0,
            "attempts": 0,
            "embedding": None,
            "scores": [],
            "expires_at": self.clock() + self.session_ttl_sec,
        }
        self.store.put(f"session:{session_id}", session, self.session_ttl_sec)
        return LivenessSessionResponse(
            session_id=session_id,
            step=1,
            total_steps=len(challenge),
            action=challenge[0],
            expires_in=self.session_ttl_sec,
            clip_max_sec=self.max_clip_ms / 1000,
        )

    def _save(self, session_id: str, session: dict) -> int:
        ttl = int(session["expires_at"] - self.clock())
        if ttl > 0:
            self.store.put(f"session:{session_id}", session, ttl)
        return max(ttl, 0)

    def submit_step(self, session_id: str, clip_path: Path) -> LivenessStepResult:
        # Atomic take: two uploads for the same step can't both run.
        session = self.store.pop(f"session:{session_id}")
        if session is None or session["expires_at"] <= self.clock():
            raise LivenessSessionNotFound()

        challenge = session["challenge"]
        step = session["step"]
        action = challenge[step]
        try:
            observations = self.analyzer.analyze(clip_path, self.sample_fps, self.max_clip_ms)
        except ClipDecodeError as e:
            self._save(session_id, session)  # a broken upload doesn't cost an attempt
            raise InvalidClip(str(e)) from None

        outcome = self._check_step(action, observations)

        def result(**kw) -> LivenessStepResult:
            c = outcome.check
            return LivenessStepResult(
                session_id=session_id,
                step=step + 1,
                total_steps=len(challenge),
                action=action,
                passed=outcome.passed,
                reason=outcome.reason,
                at_ms=c.detected_at if c else None,
                check=StepCheck(measured=c.measured, needed=c.needed, passes_when=c.passes_when) if c else None,
                score=outcome.score,
                frames_analyzed=outcome.frames,
                **kw,
            )

        if outcome.passed and session["embedding"] is not None:
            first = np.asarray(session["embedding"], dtype="float32")
            if float(np.dot(first, outcome.embedding)) < self.face_match_threshold:
                outcome.passed, outcome.reason = False, FACE_CHANGED
                # another person mid-session: end it, no retry
                return result(attempts_left=0, completed=True, is_live=False)

        if not outcome.passed:
            session["attempts"] += 1
            attempts_left = self.max_attempts - session["attempts"]
            if attempts_left <= 0:
                return result(attempts_left=0, completed=True, is_live=False)
            self._save(session_id, session)
            return result(
                attempts_left=attempts_left,
                next_step=step + 1,  # same step again
                next_action=action,
                completed=False,
            )

        if session["embedding"] is None:
            session["embedding"] = outcome.embedding.tolist()
        session["scores"].append(outcome.score)
        session["step"] = step + 1
        session["attempts"] = 0

        if session["step"] < len(challenge):
            self._save(session_id, session)
            return result(
                attempts_left=self.max_attempts,
                next_step=step + 2,
                next_action=challenge[step + 1],
                completed=False,
            )

        token = secrets.token_urlsafe(32)
        self.store.put(
            f"token:{token}",
            {"session_id": session_id, "embedding": session["embedding"]},
            self.token_ttl_sec,
        )
        final = result(
            attempts_left=self.max_attempts,
            completed=True,
            is_live=True,
            liveness_token=token,
            token_expires_in=self.token_ttl_sec,
        )
        final.score = sum(session["scores"]) / len(session["scores"])
        return final

    # -- one step --

    def _check_step(self, action: str, observations: List[FrameObservation]) -> _StepOutcome:
        frames = len(observations)

        def fail(reason, check=None, score=None):
            return _StepOutcome(False, reason, check, score, None, frames)

        span = observations[-1].timestamp_ms - observations[0].timestamp_ms
        if frames < MIN_FRAMES or span < MIN_SPAN_MS:
            return fail(CLIP_TOO_SHORT)

        single = sum(1 for o in observations if len(o.faces) == 1)
        if single / frames < MIN_FACE_COVERAGE:
            many = sum(1 for o in observations if len(o.faces) > 1)
            none = sum(1 for o in observations if not o.faces)
            if many > none:
                return fail(MULTIPLE_FACES)
            return fail(NO_FACE if single == 0 else FACE_NOT_CONTINUOUS)

        samples = to_samples(observations, self.mirrored)
        for prev, cur in zip(samples, samples[1:]):
            if iou(prev.face.bbox, cur.face.bbox) < MIN_TRACK_IOU:
                return fail(FACE_CHANGED)

        check = check_action(action, samples, self.thresholds)
        frontal = [s for s in samples if abs(s.yaw) <= self.thresholds.turn_yaw / 2] or samples
        score = self._passive_score(frontal)
        if check.detected_at is None:
            return fail(ACTION_NOT_DETECTED, check, score)
        if score is None:
            return fail(LIVENESS_ERROR, check)
        if score < self.threshold:
            return fail(SPOOF_DETECTED, check, score)

        best = max(frontal, key=lambda s: s.face.det_score)
        return _StepOutcome(True, None, check, score, self.analyzer.embed(best.image, best.face), frames)

    def _passive_score(self, samples: List[Sample]) -> Optional[float]:
        if not samples:
            return None
        n = min(PASSIVE_FRAMES, len(samples))
        picks = [samples[round(i * (len(samples) - 1) / max(n - 1, 1))] for i in range(n)]
        scores = []
        for s in picks:
            try:
                result = self.passive.predict(s.image, s.face.bbox, s.face.kps)
            except Exception:
                logger.exception("Passive liveness failed on a clip frame")
                continue
            if result.rejected_reason is None:
                scores.append(result.score)
        return sum(scores) / len(scores) if scores else None

    # -- tokens --

    def consume_token(self, token: str, embedding: np.ndarray) -> None:
        """Validate a liveness token for the face in a /verify image. Single use: a token is
        spent on the first attempt, even when the face does not match."""
        data = self.store.pop(f"token:{token}")
        if data is None:
            raise InvalidLivenessToken(reason="token_invalid_or_expired")
        stored = np.asarray(data["embedding"], dtype="float32")
        if float(np.dot(stored, embedding)) < self.face_match_threshold:
            raise InvalidLivenessToken(reason="face_mismatch")
