import json
import os
from typing import List, Optional

import numpy as np
import pytest

# Settings require API_KEY; set it before any app import so tests don't need a .env.
os.environ.setdefault("API_KEY", "test")

from app.domain.models.user import User  # noqa: E402
from app.domain.schemas.user import (  # noqa: E402
    AntiSpoofCheck,
    LivenessChecks,
    LivenessResult,
    QualityCheck,
)
from app.interfaces.embedder import AnalyzedImage, DetectedFace, FaceEmbedder  # noqa: E402
from app.interfaces.liveness_detector import LivenessDetector, LivenessScore  # noqa: E402
from app.interfaces.repositories.face_index import FaceIndexRepository  # noqa: E402
from app.interfaces.repositories.user_repository import UserRepository  # noqa: E402


class FakeUserRepository(UserRepository):
    def __init__(self):
        self.store: dict[str, User] = {}

    def get(self, user_id: str) -> Optional[User]:
        return self.store.get(user_id)

    def add(self, user_id: str, embedding_json: str) -> User:
        user = User(id=user_id, embedding=embedding_json)
        self.store[user_id] = user
        return user

    def update_embedding(self, user_id: str, embedding_json: str) -> User:
        self.store[user_id].embedding = embedding_json
        return self.store[user_id]

    def list_all(self) -> List[User]:
        return list(self.store.values())


class FakeFaceIndex(FaceIndexRepository):
    def __init__(self):
        self.items: list[tuple[str, np.ndarray]] = []

    def add(self, user_id, embedding):
        self.items.append((user_id, np.asarray(embedding, dtype="float32")))

    def search(self, embedding):
        if not self.items:
            return None, 0.0
        embedding = np.asarray(embedding, dtype="float32")
        scores = [(uid, float(np.dot(embedding, vec))) for uid, vec in self.items]
        return max(scores, key=lambda x: x[1])

    def rebuild(self, items):
        self.items = [(uid, np.asarray(emb, dtype="float32")) for uid, emb in items]

    def __len__(self):
        return len(self.items)


class FakeEmbedder(FaceEmbedder):
    """Maps image bytes (a JSON list) straight to a normalized embedding."""

    def extract(self, image_bytes: bytes) -> Optional[np.ndarray]:
        if not image_bytes:
            return None
        vec = np.array(json.loads(image_bytes), dtype="float32")
        return vec / np.linalg.norm(vec)

    def detect(self, image_bytes: bytes) -> Optional[AnalyzedImage]:
        emb = self.extract(image_bytes)
        faces = []
        if emb is not None:
            faces.append(
                DetectedFace(
                    bbox=(100.0, 100.0, 300.0, 300.0),
                    landmarks=np.zeros((5, 2), dtype="float32"),
                    det_score=0.99,
                    embedding=emb,
                )
            )
        return AnalyzedImage(image=np.zeros((480, 640, 3), dtype=np.uint8), faces=faces)


class FakeLivenessDetector(LivenessDetector):
    """Returns a fixed score; set `.score` in a test to simulate a spoof."""

    def __init__(self, score: float = 0.99):
        self.score = score
        self.calls: list[tuple[np.ndarray, tuple]] = []

    def predict(self, image, bbox, landmarks=None) -> LivenessScore:
        self.calls.append((image, tuple(bbox)))
        return LivenessScore(score=self.score, model_scores={"fake": self.score})


class StubLivenessChecker:
    """Stands in for LivenessChecker: returns a fixed verdict without looking at the image."""

    def __init__(self, mode="report", is_live=True, reason=None, score=0.95):
        quality_reason = reason if reason not in (None, "spoof_detected") else None
        self.result = LivenessResult(
            is_live=is_live,
            score=score,
            mode=mode,
            reason=reason,
            checks=LivenessChecks(
                quality=QualityCheck(passed=quality_reason is None, reason=quality_reason),
                anti_spoof=AntiSpoofCheck(score=score),
            ),
        )
        self.calls = 0

    def check(self, image, faces):
        self.calls += 1
        return self.result



@pytest.fixture
def user_repo():
    return FakeUserRepository()


@pytest.fixture
def face_index():
    return FakeFaceIndex()


@pytest.fixture
def embedder():
    return FakeEmbedder()


@pytest.fixture
def liveness_detector():
    return FakeLivenessDetector()
