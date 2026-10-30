from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, Optional, Sequence

import numpy as np


@dataclass(frozen=True)
class LivenessScore:
    """Probability that a face is a live person (1.0) rather than a spoof (0.0)."""

    score: float
    model_scores: Dict[str, float] = field(default_factory=dict)
    # Set when the model could not judge the face (e.g. face too close to the image edge);
    # `score` is then 0.0.
    rejected_reason: Optional[str] = None


class LivenessDetector(ABC):
    """Port for passive (single-image) face anti-spoofing."""

    @abstractmethod
    def predict(
        self,
        image: np.ndarray,
        bbox: Sequence[float],
        landmarks: Optional[np.ndarray] = None,
    ) -> LivenessScore:
        """Score one face.

        image: full BGR frame (H, W, 3), as decoded by OpenCV.
        bbox: face box (x1, y1, x2, y2) in image pixels, as returned by the detector.
        landmarks: (5, 2) face landmarks from the detector; required by aligned-crop models.
        """
        ...
