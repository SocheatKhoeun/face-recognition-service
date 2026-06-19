import json

from app.core.exceptions import NoFaceDetected, NoUsersRegistered
from app.domain.schemas.user import RegisterResponse, VerifyResponse
from app.interfaces.embedder import FaceEmbedder
from app.interfaces.repositories.face_index import FaceIndexRepository
from app.interfaces.repositories.user_repository import UserRepository


class FaceService:
    def __init__(
        self,
        users: UserRepository,
        index: FaceIndexRepository,
        embedder: FaceEmbedder,
        threshold: float,
    ):
        self.users = users
        self.index = index
        self.embedder = embedder
        self.threshold = threshold

    def register(self, user_id: str, image_bytes: bytes) -> RegisterResponse:
        emb = self.embedder.extract(image_bytes)
        if emb is None:
            raise NoFaceDetected()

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
            message=message, user_id=user_id, embedding=emb.tolist()
        )

    def verify(self, image_bytes: bytes) -> VerifyResponse:
        if len(self.index) == 0:
            raise NoUsersRegistered()

        emb = self.embedder.extract(image_bytes)
        if emb is None:
            raise NoFaceDetected()

        user_id, score = self.index.search(emb)
        matched = score > self.threshold

        return VerifyResponse(
            user_id=user_id if matched else None,
            score=score,
            match=matched,
        )

    def _reload_index(self) -> None:
        self.index.rebuild(
            (user.id, json.loads(user.embedding)) for user in self.users.list_all()
        )
