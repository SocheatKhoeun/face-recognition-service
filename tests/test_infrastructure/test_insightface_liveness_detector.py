from pathlib import Path

import cv2
import pytest

from app.infrastructure.insightface_embedder import InsightFaceEmbedder

ADDON = Path("~/.insightface/addons/liveness.onnx").expanduser()
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "liveness"

# Needs the buffalo_l models and the liveness addon already downloaded; no downloads in tests.
pytestmark = pytest.mark.skipif(
    not ADDON.exists() or not Path("~/.insightface/models/buffalo_l").expanduser().exists(),
    reason="InsightFace models / liveness addon not downloaded",
)


@pytest.fixture(scope="module")
def models():
    from app.infrastructure.insightface_liveness_detector import InsightFaceLivenessDetector

    return InsightFaceEmbedder("buffalo_l", 640, -1), InsightFaceLivenessDetector()


@pytest.mark.parametrize(
    "name, is_real",
    [("image_T1.jpg", True), ("image_F1.jpg", False), ("image_F2.jpg", False)],
)
def test_sample_images(models, name, is_real):
    embedder, detector = models
    analyzed = embedder.detect((FIXTURES / name).read_bytes())
    face = analyzed.faces[0]

    result = detector.predict(analyzed.image, face.bbox, face.landmarks)

    assert result.rejected_reason is None
    assert (result.score >= 0.8) is is_real


def test_needs_landmarks(models):
    _, detector = models
    img = cv2.imread(str(FIXTURES / "image_T1.jpg"))
    with pytest.raises(ValueError):
        detector.predict(img, (117, 104, 294, 349))
