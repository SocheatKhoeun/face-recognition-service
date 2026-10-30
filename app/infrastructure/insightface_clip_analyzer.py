from pathlib import Path
from typing import List, Optional

import cv2
import numpy as np
from insightface.app import FaceAnalysis
from insightface.app.common import Face

from app.interfaces.clip_analyzer import (
    ClipDecodeError,
    ClipFaceAnalyzer,
    FrameFace,
    FrameObservation,
)


class InsightFaceClipAnalyzer(ClipFaceAnalyzer):
    """Detection + 106-point landmarks per sampled frame; recognition only on request.

    Uses a smaller detector input (selfie faces are large): ~12 ms per frame on the M4 CPU.
    """

    def __init__(
        self,
        model_name: str,
        det_size: int = 320,
        max_side: int = 640,
        providers: Optional[List[str]] = None,
    ):
        app = FaceAnalysis(
            name=model_name,
            allowed_modules=["detection", "landmark_2d_106", "recognition"],
            providers=providers or ["CPUExecutionProvider"],
        )
        app.prepare(ctx_id=-1, det_size=(det_size, det_size))
        self._det = app.det_model
        self._lmk = app.models["landmark_2d_106"]
        self._rec = app.models["recognition"]
        self._max_side = max_side

    def _downscale(self, frame: np.ndarray) -> np.ndarray:
        h, w = frame.shape[:2]
        scale = self._max_side / max(h, w)
        if scale >= 1:
            return frame
        return cv2.resize(frame, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)

    def _faces(self, image: np.ndarray) -> List[FrameFace]:
        bboxes, kpss = self._det.detect(image, max_num=0, metric="default")
        faces = []
        for i in range(bboxes.shape[0]):
            face = Face(bbox=bboxes[i, :4], kps=kpss[i], det_score=bboxes[i, 4])
            self._lmk.get(image, face)
            faces.append(
                FrameFace(
                    bbox=tuple(float(v) for v in bboxes[i, :4]),
                    kps=np.asarray(kpss[i], dtype="float32"),
                    landmarks_106=np.asarray(face.landmark_2d_106, dtype="float32"),
                    det_score=float(bboxes[i, 4]),
                )
            )
        return faces

    def analyze(self, clip_path: Path, sample_fps: float, max_duration_ms: int) -> List[FrameObservation]:
        cap = cv2.VideoCapture(str(clip_path))
        if not cap.isOpened():
            raise ClipDecodeError("Cannot open clip")
        try:
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            step_ms = 1000.0 / sample_fps
            next_ms = 0.0
            index = -1
            observations = []
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                index += 1
                t_ms = cap.get(cv2.CAP_PROP_POS_MSEC)
                if t_ms <= 0 and index > 0:  # some containers report no timestamps
                    t_ms = index * 1000.0 / fps
                if t_ms > max_duration_ms:
                    break
                # half a source frame of tolerance: timestamps are rounded per container
                if t_ms + 500.0 / fps < next_ms:
                    continue
                next_ms = max(next_ms, t_ms) + step_ms  # no burst after a timestamp gap (VFR)
                image = self._downscale(frame)
                observations.append(FrameObservation(int(t_ms), image, self._faces(image)))
        finally:
            cap.release()

        if not observations:
            raise ClipDecodeError("Clip has no video frames")
        return observations

    def embed(self, image: np.ndarray, face: FrameFace) -> np.ndarray:
        f = Face(bbox=np.asarray(face.bbox), kps=face.kps, det_score=face.det_score)
        self._rec.get(image, f)
        return (f.embedding / np.linalg.norm(f.embedding)).astype("float32")
