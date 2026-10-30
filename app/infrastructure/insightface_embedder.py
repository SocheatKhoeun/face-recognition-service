from typing import List, Optional

import cv2
import numpy as np
from insightface.app import FaceAnalysis

from app.interfaces.embedder import AnalyzedImage, DetectedFace, FaceEmbedder


class InsightFaceEmbedder(FaceEmbedder):
    def __init__(
        self,
        model_name: str,
        det_size: int,
        ctx_id: int,
        providers: Optional[List[str]] = None,
    ):
        # Only detection + recognition are used; skipping landmarks/genderage saves ~30 % per call.
        self.app = FaceAnalysis(
            name=model_name,
            allowed_modules=["detection", "recognition"],
            providers=providers or ["CPUExecutionProvider"],
        )
        self.app.prepare(ctx_id=ctx_id, det_size=(det_size, det_size))

    def detect(self, image_bytes: bytes) -> Optional[AnalyzedImage]:
        npimg = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(npimg, cv2.IMREAD_COLOR)
        if img is None:
            return None

        faces = [
            DetectedFace(
                bbox=tuple(float(v) for v in f.bbox),
                landmarks=np.asarray(f.kps, dtype="float32"),
                det_score=float(f.det_score),
                # normalize for cosine similarity
                embedding=(f.embedding / np.linalg.norm(f.embedding)).astype("float32"),
            )
            for f in self.app.get(img)
        ]
        return AnalyzedImage(image=img, faces=faces)

    def extract(self, image_bytes: bytes) -> Optional[np.ndarray]:
        analyzed = self.detect(image_bytes)
        if analyzed is None or not analyzed.faces:
            return None
        return analyzed.faces[0].embedding
