from abc import ABC, abstractmethod
from typing import Iterable, Optional, Sequence, Tuple

import numpy as np


class FaceIndexRepository(ABC):
    """Vector index port: maps face embeddings to user ids."""

    @abstractmethod
    def add(self, user_id: str, embedding: np.ndarray) -> None:
        ...

    @abstractmethod
    def search(self, embedding: np.ndarray) -> Tuple[Optional[str], float]:
        """Return (best_user_id, score) or (None, 0.0) when the index is empty."""
        ...

    @abstractmethod
    def rebuild(self, items: Iterable[Tuple[str, Sequence[float]]]) -> None:
        ...

    @abstractmethod
    def __len__(self) -> int:
        ...
