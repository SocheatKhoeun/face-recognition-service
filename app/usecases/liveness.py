import logging
from typing import List, Optional

import cv2
import numpy as np

from app.domain.schemas.user import (
    AntiSpoofCheck,
    LivenessChecks,
    LivenessResult,
    QualityCheck,
)
from app.interfaces.embedder import DetectedFace
from app.interfaces.liveness_detector import LivenessDetector

logger = logging.getLogger(__name__)

# Quality reasons, in the order they are checked.
NO_FACE = "no_face"
MULTIPLE_FACES = "multiple_faces"
FACE_TOO_SMALL = "face_too_small"
FACE_OUT_OF_FRAME = "face_out_of_frame"
TOO_BLURRY = "too_blurry"
BAD_POSE = "bad_pose"
QUALITY_REASONS = {NO_FACE, MULTIPLE_FACES, FACE_TOO_SMALL, FACE_OUT_OF_FRAME, TOO_BLURRY, BAD_POSE}

SPOOF_DETECTED = "spoof_detected"
LIVENESS_ERROR = "liveness_error"

_SHARPNESS_CROP_PX = 112  # face is resized to this before measuring blur, so size doesn't matter


def face_size(face: DetectedFace) -> float:
    x1, y1, x2, y2 = face.bbox
    return min(x2 - x1, y2 - y1)


def sharpness(image: np.ndarray, face: DetectedFace) -> float:
    """Variance of the Laplacian on the face crop: low = blurry."""
    h, w = image.shape[:2]
    x1, y1, x2, y2 = (int(round(v)) for v in face.bbox)
    crop = image[max(0, y1) : min(h, y2), max(0, x1) : min(w, x2)]
    if crop.size == 0:
        return 0.0
    gray = cv2.cvtColor(cv2.resize(crop, (_SHARPNESS_CROP_PX, _SHARPNESS_CROP_PX)), cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def yaw_ratio(face: DetectedFace) -> float:
    """Horizontal nose offset from the eye midpoint, in eye distances. ~0 = frontal."""
    return yaw_from_landmarks(face.landmarks)


def yaw_from_landmarks(landmarks: np.ndarray) -> float:
    """Same as yaw_ratio, from the 5 detector landmarks.

    Positive = nose toward the image's right = the person turned to *their* left
    (in an un-mirrored camera image)."""
    left_eye, right_eye, nose = landmarks[0], landmarks[1], landmarks[2]
    eye_dist = float(np.linalg.norm(right_eye - left_eye))
    if eye_dist == 0:
        return float("inf")
    return float((nose[0] - (left_eye[0] + right_eye[0]) / 2) / eye_dist)


def is_out_of_frame(image: np.ndarray, face: DetectedFace) -> bool:
    h, w = image.shape[:2]
    x1, y1, x2, y2 = face.bbox
    return x1 < 0 or y1 < 0 or x2 > w or y2 > h


class LivenessChecker:
    """Passive liveness for one selfie: quality gate, then the anti-spoof model.

    Pure logic around the LivenessDetector port, so it is unit-tested with a fake detector.
    """

    def __init__(
        self,
        detector: LivenessDetector,
        mode: str,
        threshold: float,
        min_face_px: int,
        min_sharpness: float,
        max_yaw: float,
    ):
        self.detector = detector
        self.mode = mode
        self.threshold = threshold
        self.min_face_px = min_face_px
        self.min_sharpness = min_sharpness
        self.max_yaw = max_yaw

    def quality_reason(self, image: np.ndarray, faces: List[DetectedFace]) -> Optional[str]:
        if not faces:
            return NO_FACE
        if len(faces) > 1:
            return MULTIPLE_FACES
        face = faces[0]
        if face_size(face) < self.min_face_px:
            return FACE_TOO_SMALL
        if is_out_of_frame(image, face):
            return FACE_OUT_OF_FRAME
        if sharpness(image, face) < self.min_sharpness:
            return TOO_BLURRY
        if abs(yaw_ratio(face)) > self.max_yaw:
            return BAD_POSE
        return None

    def check(self, image: np.ndarray, faces: List[DetectedFace]) -> LivenessResult:
        quality = self.quality_reason(image, faces)

        # Score the face even when quality fails, so `report` mode shows both.
        score: Optional[float] = None
        spoof_reason: Optional[str] = None
        if faces:
            face = faces[0]
            try:
                result = self.detector.predict(image, face.bbox, face.landmarks)
            except Exception:
                logger.exception("Liveness model failed")
                spoof_reason = LIVENESS_ERROR
            else:
                if result.rejected_reason:
                    quality = quality or result.rejected_reason
                else:
                    score = result.score
                    if score < self.threshold:
                        spoof_reason = SPOOF_DETECTED

        reason = quality or spoof_reason
        return LivenessResult(
            is_live=reason is None,
            score=score,
            mode=self.mode,
            reason=reason,
            checks=LivenessChecks(
                quality=QualityCheck(passed=quality is None, reason=quality),
                anti_spoof=AntiSpoofCheck(score=score),
            ),
        )
