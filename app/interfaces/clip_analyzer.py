from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

import numpy as np


class ClipDecodeError(Exception):
    """The uploaded clip could not be opened or has no video frames."""


@dataclass(frozen=True)
class FrameFace:
    bbox: Tuple[float, float, float, float]  # x1, y1, x2, y2
    kps: np.ndarray  # (5, 2): left eye, right eye, nose, left mouth, right mouth (image left/right)
    landmarks_106: np.ndarray  # (106, 2); eyes are points 33-42 and 87-96
    det_score: float


@dataclass(frozen=True)
class FrameObservation:
    timestamp_ms: int
    image: np.ndarray  # BGR, downscaled for analysis
    faces: List[FrameFace]


class ClipFaceAnalyzer(ABC):
    """Port: decode a short selfie clip and find faces with dense landmarks in sampled frames."""

    @abstractmethod
    def analyze(self, clip_path: Path, sample_fps: float, max_duration_ms: int) -> List[FrameObservation]:
        """Frames sampled at about `sample_fps`, up to `max_duration_ms`. Raises ClipDecodeError."""
        ...

    @abstractmethod
    def embed(self, image: np.ndarray, face: FrameFace) -> np.ndarray:
        """Normalized recognition embedding of one face (same model as /verify)."""
        ...
