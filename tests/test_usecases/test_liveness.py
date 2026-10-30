from pathlib import Path

import cv2
import numpy as np
import pytest

from app.interfaces.embedder import DetectedFace
from app.interfaces.liveness_detector import LivenessScore
from app.usecases import liveness as lv
from app.usecases.liveness import LivenessChecker

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "liveness"
# Real face in image_T1.jpg (box from InsightFace buffalo_l).
BBOX = (117.0, 104.0, 294.0, 349.0)
FRONTAL = np.array([[170, 200], [240, 200], [205, 245], [178, 290], [232, 290]], dtype="float32")


@pytest.fixture(scope="module")
def image():
    img = cv2.imread(str(FIXTURES / "image_T1.jpg"))
    assert img is not None
    return img


def face(bbox=BBOX, landmarks=FRONTAL):
    return DetectedFace(bbox=bbox, landmarks=landmarks, det_score=0.99, embedding=np.ones(3))


def checker(detector, mode="report"):
    return LivenessChecker(
        detector, mode=mode, threshold=0.8, min_face_px=112, min_sharpness=60, max_yaw=0.4
    )


def test_live_face_passes(image, liveness_detector):
    result = checker(liveness_detector).check(image, [face()])

    assert result.is_live is True
    assert result.reason is None
    assert result.score == pytest.approx(0.99)
    assert result.checks.quality.passed is True
    assert result.mode == "report"
    # the detector gets the landmarks too (aligned-crop models need them)
    assert liveness_detector.calls[0][1] == BBOX


def test_spoof_detected(image, liveness_detector):
    liveness_detector.score = 0.1

    result = checker(liveness_detector, mode="enforce").check(image, [face()])

    assert result.is_live is False
    assert result.reason == lv.SPOOF_DETECTED
    assert result.score == pytest.approx(0.1)
    assert result.checks.quality.passed is True
    assert result.mode == "enforce"


def test_score_exactly_at_threshold_is_live(image, liveness_detector):
    liveness_detector.score = 0.8
    assert checker(liveness_detector).check(image, [face()]).is_live is True


@pytest.mark.parametrize(
    "faces_fn, reason",
    [
        (lambda img: [], lv.NO_FACE),
        (lambda img: [face(), face()], lv.MULTIPLE_FACES),
        (lambda img: [face(bbox=(117.0, 104.0, 200.0, 190.0))], lv.FACE_TOO_SMALL),
        (lambda img: [face(bbox=(-20.0, 104.0, 294.0, 349.0))], lv.FACE_OUT_OF_FRAME),
        (
            lambda img: [face(landmarks=FRONTAL + np.array([[0, 0], [0, 0], [40, 0], [0, 0], [0, 0]]))],
            lv.BAD_POSE,
        ),
    ],
)
def test_quality_reasons(image, liveness_detector, faces_fn, reason):
    result = checker(liveness_detector).check(image, faces_fn(image))

    assert result.is_live is False
    assert result.reason == reason
    assert result.checks.quality == lv.QualityCheck(passed=False, reason=reason)


def test_blurry_face(image, liveness_detector):
    blurred = cv2.GaussianBlur(image, (0, 0), 4)

    result = checker(liveness_detector).check(blurred, [face()])

    assert result.reason == lv.TOO_BLURRY


def test_quality_failure_still_reports_anti_spoof_score(image, liveness_detector):
    result = checker(liveness_detector).check(image, [face(), face()])

    assert result.reason == lv.MULTIPLE_FACES
    assert result.checks.anti_spoof.score == pytest.approx(0.99)


def test_quality_reason_wins_over_spoof(image, liveness_detector):
    liveness_detector.score = 0.1
    result = checker(liveness_detector).check(image, [face(), face()])

    assert result.reason == lv.MULTIPLE_FACES


def test_model_rejection_becomes_quality_reason(image):
    class Rejecting:
        def predict(self, image, bbox, landmarks=None):
            return LivenessScore(score=0.0, rejected_reason="face_out_of_frame")

    result = checker(Rejecting()).check(image, [face()])

    assert result.is_live is False
    assert result.reason == lv.FACE_OUT_OF_FRAME
    assert result.score is None


def test_model_error_fails_closed(image):
    class Broken:
        def predict(self, image, bbox, landmarks=None):
            raise RuntimeError("alignment failed")

    result = checker(Broken()).check(image, [face()])

    assert result.is_live is False
    assert result.reason == lv.LIVENESS_ERROR
    assert result.score is None


def test_yaw_ratio_frontal_and_turned():
    assert abs(lv.yaw_ratio(face())) < 0.05
    turned = FRONTAL.copy()
    turned[2, 0] += 40
    assert lv.yaw_ratio(face(landmarks=turned)) > 0.4
