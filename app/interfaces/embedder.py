from abc import ABC, abstractmethod
from typing import Optional

import numpy as np


class FaceEmbedder(ABC):
    """Port for turning raw image bytes into a normalized face embedding."""

    @abstractmethod
    def extract(self, image_bytes: bytes) -> Optional[np.ndarray]:
        """Return the embedding, or None if no face is found."""
        ...
