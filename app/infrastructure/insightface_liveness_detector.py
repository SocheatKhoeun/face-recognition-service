from typing import List, Optional, Sequence

import numpy as np
from insightface.addons import Liveness, ensure_addon

from app.interfaces.liveness_detector import LivenessDetector, LivenessScore


class InsightFaceLivenessDetector(LivenessDetector):
    """InsightFace RGB liveness addon (80x80 crop aligned on the 5 landmarks).

    The model (`liveness.onnx`, 1.5 MB) is downloaded on first use to
    `~/.insightface/addons/` and verified by SHA-256. Licence: InsightFace pretrained models
    are for non-commercial research only.
    """

    name = "insightface_liveness"

    def __init__(self, root: str = "~/.insightface", providers: Optional[List[str]] = None):
        # threshold only affects the addon's own is_live flag; we apply LIVENESS_THRESHOLD ourselves
        self.model = Liveness(
            ensure_addon("liveness", root=root),
            providers=providers or ["CPUExecutionProvider"],
        )

    def predict(
        self,
        image: np.ndarray,
        bbox: Sequence[float],
        landmarks: Optional[np.ndarray] = None,
    ) -> LivenessScore:
        if landmarks is None:
            raise ValueError("InsightFace liveness needs the 5 face landmarks")
        result = self.model.predict(image, landmarks)
        if result["status"] != "ok":
            # e.g. the aligned crop falls too far outside the image (face at the edge)
            return LivenessScore(score=0.0, rejected_reason="face_out_of_frame")
        score = float(result["live_score"])
        return LivenessScore(score=score, model_scores={self.name: score})
