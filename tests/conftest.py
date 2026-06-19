import json
from typing import List, Optional

import numpy as np
import pytest

from app.domain.models.user import User
from app.interfaces.embedder import FaceEmbedder
from app.interfaces.repositories.face_index import FaceIndexRepository
from app.interfaces.repositories.user_repository import UserRepository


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


@pytest.fixture
def user_repo():
    return FakeUserRepository()


@pytest.fixture
def face_index():
    return FakeFaceIndex()


@pytest.fixture
def embedder():
    return FakeEmbedder()
