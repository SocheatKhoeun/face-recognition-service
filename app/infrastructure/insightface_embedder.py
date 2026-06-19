from typing import Optional

import cv2
import numpy as np
from insightface.app import FaceAnalysis

from app.interfaces.embedder import FaceEmbedder


class InsightFaceEmbedder(FaceEmbedder):
    def __init__(self, model_name: str, det_size: int, ctx_id: int):
        self.app = FaceAnalysis(name=model_name)
        self.app.prepare(ctx_id=ctx_id, det_size=(det_size, det_size))

    def extract(self, image_bytes: bytes) -> Optional[np.ndarray]:
        npimg = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(npimg, cv2.IMREAD_COLOR)
        if img is None:
            return None

        faces = self.app.get(img)
        if len(faces) == 0:
            return None

        emb = faces[0].embedding.astype("float32")
        # normalize for cosine similarity
        return emb / np.linalg.norm(emb)
