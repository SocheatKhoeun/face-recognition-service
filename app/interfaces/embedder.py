from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np


@dataclass(frozen=True)
class DetectedFace:
    bbox: Tuple[float, float, float, float]  # x1, y1, x2, y2 in image pixels
    landmarks: np.ndarray  # (5, 2): left eye, right eye, nose, left mouth, right mouth
    det_score: float
    embedding: np.ndarray  # normalized


@dataclass(frozen=True)
class AnalyzedImage:
    image: np.ndarray  # decoded BGR frame (H, W, 3)
    faces: List[DetectedFace]  # best detection first


class FaceEmbedder(ABC):
    """Port for turning raw image bytes into a normalized face embedding."""

    @abstractmethod
    def extract(self, image_bytes: bytes) -> Optional[np.ndarray]:
        """Return the embedding, or None if no face is found."""
        ...

    @abstractmethod
    def detect(self, image_bytes: bytes) -> Optional[AnalyzedImage]:
        """Decode the image and return every face with its box, landmarks and embedding.

        None if the bytes are not a decodable image.
        """
        ...
