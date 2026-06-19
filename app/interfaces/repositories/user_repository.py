from abc import ABC, abstractmethod
from typing import List, Optional

from app.domain.models.user import User


class UserRepository(ABC):
    @abstractmethod
    def get(self, user_id: str) -> Optional[User]:
        ...

    @abstractmethod
    def add(self, user_id: str, embedding_json: str) -> User:
        ...

    @abstractmethod
    def update_embedding(self, user_id: str, embedding_json: str) -> User:
        ...

    @abstractmethod
    def list_all(self) -> List[User]:
        ...
