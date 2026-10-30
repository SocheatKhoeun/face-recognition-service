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
        tokens: Optional[ActiveLivenessService] = None,  # None = active liveness disabled
        require_token_verify: bool = False,
        require_token_embed: bool = False,
    ):
        self.users = users
        self.index = index
        self.embedder = embedder
        self.threshold = threshold
        self.liveness = liveness
        self.tokens = tokens
        self.require_token_verify = require_token_verify
        self.require_token_embed = require_token_embed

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

    def _check_token(self, token: Optional[str], emb: np.ndarray, required: bool) -> Optional[bool]:
        """True if a valid active-liveness token was given for this face; None if none given."""
        if token:
            if self.tokens is None:
                raise InvalidLivenessToken(reason="active_liveness_disabled")
            self.tokens.consume_token(token, emb)
            return True
        if required:
            raise InvalidLivenessToken(reason="token_required")
        return None

    @staticmethod
    def _rejected(liveness: Optional[LivenessResult]) -> bool:
        return liveness is not None and liveness.mode == "enforce" and not liveness.is_live

    def register(
        self, user_id: str, image_bytes: bytes, liveness_token: Optional[str] = None
    ) -> RegisterResponse:
        emb, liveness = self._analyze(image_bytes)
        # checked before anything is saved: a bad token never registers a face
        token_verified = self._check_token(liveness_token, emb, self.require_token_embed)
        if self._rejected(liveness):
            if liveness.reason in QUALITY_REASONS:
                raise PoorImageQuality(reason=liveness.reason)
            raise LivenessCheckFailed(reason=liveness.reason)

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

        return RegisterResponse(
            message=message,
            user_id=user_id,
            embedding=emb.tolist(),
            liveness=liveness,
            liveness_token_verified=token_verified,
        )

    def verify(
        self,
        image_bytes: bytes,
        user_id: Optional[str] = None,
        liveness_token: Optional[str] = None,
    ) -> VerifyResponse:
        if user_id is not None:
            return self._verify_against_user(image_bytes, user_id, liveness_token)

        if len(self.index) == 0:
            raise NoUsersRegistered()

        emb, liveness = self._analyze(image_bytes)
        token_verified = self._check_token(liveness_token, emb, self.require_token_verify)
        if self._rejected(liveness):
            return self._liveness_rejected(liveness)

        matched_id, score = self.index.search(emb)
        matched = score > self.threshold

        return VerifyResponse(
            user_id=matched_id if matched else None,
            score=score,
            match=matched,
            liveness=liveness,
            liveness_token_verified=token_verified,
        )

    def _verify_against_user(
        self, image_bytes: bytes, user_id: str, liveness_token: Optional[str] = None
    ) -> VerifyResponse:
        user = self.users.get(user_id)
        if user is None:
            raise UserNotFound()

        emb, liveness = self._analyze(image_bytes)
        token_verified = self._check_token(liveness_token, emb, self.require_token_verify)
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
            liveness_token_verified=token_verified,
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
