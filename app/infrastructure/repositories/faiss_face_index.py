from typing import Iterable, List, Optional, Sequence, Tuple

import faiss
import numpy as np

from app.interfaces.repositories.face_index import FaceIndexRepository


class FaissFaceIndex(FaceIndexRepository):
    """In-memory FAISS index (inner-product / cosine on normalized vectors)."""

    def __init__(self, dim: int):
        self.dim = dim
        self.index = faiss.IndexFlatIP(dim)
        self.user_ids: List[str] = []

    def add(self, user_id: str, embedding: np.ndarray) -> None:
        self.index.add(np.array([embedding]).astype("float32"))
        self.user_ids.append(user_id)

    def search(self, embedding: np.ndarray) -> Tuple[Optional[str], float]:
        if self.index.ntotal == 0:
            return None, 0.0
        distances, indices = self.index.search(
            np.array([embedding]).astype("float32"), k=1
        )
        return self.user_ids[int(indices[0][0])], float(distances[0][0])

    def rebuild(self, items: Iterable[Tuple[str, Sequence[float]]]) -> None:
        # IndexFlatIP can't edit/remove a single vector, so rebuild from scratch.
        self.index = faiss.IndexFlatIP(self.dim)
        self.user_ids = []
        for user_id, embedding in items:
            self.add(user_id, np.array(embedding, dtype="float32"))

    def __len__(self) -> int:
        return len(self.user_ids)
