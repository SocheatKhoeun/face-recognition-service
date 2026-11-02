import json
from typing import Optional, Tuple

import numpy as np

from app.core.exceptions import (
    InvalidLivenessToken,
    LivenessCheckFailed,
    NoFaceDetected,
    NoUsersRegistered,
    PoorImageQuality,
    UserNotFound,
)
from app.domain.schemas.user import LivenessResult, RegisterResponse, VerifyResponse
from app.interfaces.embedder import FaceEmbedder
from app.interfaces.repositories.face_index import FaceIndexRepository
from app.interfaces.repositories.user_repository import UserRepository
from app.usecases.active_liveness import ActiveLivenessService
from app.usecases.liveness import QUALITY_REASONS, LivenessChecker

LIVENESS_FAILED = "liveness_failed"


class FaceService:
    def __init__(
        self,
        users: UserRepository,
        index: FaceIndexRepository,
        embedder: FaceEmbedder,
        threshold: float,
        liveness: Optional[LivenessChecker] = None,  # None = LIVENESS_MODE off
        tokens: Optional[ActiveLivenessService] = None,  # None = active liveness disabled (v2 off)
    ):
        self.users = users
        self.index = index
        self.embedder = embedder
        self.threshold = threshold
        self.liveness = liveness
        self.tokens = tokens

    def _analyze(self, image_bytes: bytes) -> Tuple[np.ndarray, Optional[LivenessResult]]:
        """Embedding of the best face, plus the liveness result when liveness is on."""
        if self.liveness is None:
            emb = self.embedder.extract(image_bytes)
            if emb is None:
                raise NoFaceDetected()
            return emb, None

        analyzed = self.embedder.detect(image_bytes)
        if analyzed is None or not analyzed.faces:
            raise NoFaceDetected()
        return analyzed.faces[0].embedding, self.liveness.check(analyzed.image, analyzed.faces)

    @staticmethod
    def _rejected(liveness: Optional[LivenessResult]) -> bool:
        return liveness is not None and liveness.mode == "enforce" and not liveness.is_live

    def register(self, user_id: str, image_bytes: bytes) -> RegisterResponse:
        emb, liveness = self._analyze(image_bytes)
        if self._rejected(liveness):
            if liveness.reason in QUALITY_REASONS:
                raise PoorImageQuality(reason=liveness.reason)
            raise LivenessCheckFailed(reason=liveness.reason)

        message = self._save_embedding(user_id, emb)
        return RegisterResponse(
            message=message,
            user_id=user_id,
            embedding=emb.tolist(),
            liveness=liveness,
        )

    def register_from_token(self, user_id: str, liveness_token: str) -> RegisterResponse:
        """Register / update a face from a passed liveness scan, without a photo: the token
        carries the embedding captured during the scan."""
        if self.tokens is None:
            raise InvalidLivenessToken(reason="active_liveness_disabled")
        emb = self.tokens.redeem_token(liveness_token)
        message = self._save_embedding(user_id, emb)
        return RegisterResponse(
            message=message,
            user_id=user_id,
            embedding=emb.tolist(),
            liveness_token_verified=True,
        )

    def _save_embedding(self, user_id: str, emb: np.ndarray) -> str:
        emb_json = json.dumps(emb.tolist())

        if self.users.get(user_id) is not None:
            # same id -> overwrite the face, then rebuild FAISS to stay in sync
            self.users.update_embedding(user_id, emb_json)
            self._reload_index()
            message = "User face updated"
        else:
            # new user -> persist first, then add to FAISS
            self.users.add(user_id, emb_json)
            self.index.add(user_id, emb)
            message = "User registered"
        return message

    def verify(self, image_bytes: bytes, user_id: Optional[str] = None) -> VerifyResponse:
        if user_id is not None:
            return self._verify_against_user(image_bytes, user_id)

        if len(self.index) == 0:
            raise NoUsersRegistered()

        emb, liveness = self._analyze(image_bytes)
        if self._rejected(liveness):
            return self._liveness_rejected(liveness)

        matched_id, score = self.index.search(emb)
        matched = score > self.threshold

        return VerifyResponse(
            user_id=matched_id if matched else None,
            score=score,
            match=matched,
            liveness=liveness,
        )

    def _verify_against_user(self, image_bytes: bytes, user_id: str) -> VerifyResponse:
        user = self.users.get(user_id)
        if user is None:
            raise UserNotFound()

        emb, liveness = self._analyze(image_bytes)
        if self._rejected(liveness):
            return self._liveness_rejected(liveness)

        stored_emb = np.array(json.loads(user.embedding), dtype="float32")
        score = float(np.dot(emb, stored_emb))
        matched = score > self.threshold

        return VerifyResponse(
            user_id=user_id if matched else None,
            score=score,
            match=matched,
            liveness=liveness,
        )

    def verify_from_token(self, liveness_token: str, user_id: Optional[str] = None) -> VerifyResponse:
        """Verify the face captured during a passed liveness scan, without a photo:
        1:1 with `user_id`, otherwise 1:N. Checks that need no token run first, so a
        missing user or empty index doesn't spend the token."""
        if self.tokens is None:
            raise InvalidLivenessToken(reason="active_liveness_disabled")

        if user_id is not None:
            user = self.users.get(user_id)
            if user is None:
                raise UserNotFound()
            emb = self.tokens.redeem_token(liveness_token)
            stored_emb = np.array(json.loads(user.embedding), dtype="float32")
            matched_id, score = user_id, float(np.dot(emb, stored_emb))
        else:
            if len(self.index) == 0:
                raise NoUsersRegistered()
            emb = self.tokens.redeem_token(liveness_token)
            matched_id, score = self.index.search(emb)

        matched = score > self.threshold
        return VerifyResponse(
            user_id=matched_id if matched else None,
            score=score,
            match=matched,
            liveness_token_verified=True,
        )

    @staticmethod
    def _liveness_rejected(liveness: LivenessResult) -> VerifyResponse:
        # No similarity score: a spoofed face should learn nothing about how close it got.
        return VerifyResponse(
            user_id=None, score=0.0, match=False, liveness=liveness, reason=LIVENESS_FAILED
        )

    def _reload_index(self) -> None:
        self.index.rebuild(
            (user.id, json.loads(user.embedding)) for user in self.users.list_all()
        )
