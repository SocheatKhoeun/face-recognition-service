from typing import List, Optional

from sqlalchemy.orm import Session

from app.domain.models.user import User
from app.interfaces.repositories.user_repository import UserRepository


class SqlAlchemyUserRepository(UserRepository):
    def __init__(self, db: Session):
        self.db = db

    def get(self, user_id: str) -> Optional[User]:
        return self.db.get(User, user_id)

    def add(self, user_id: str, embedding_json: str) -> User:
        user = User(id=user_id, embedding=embedding_json)
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def update_embedding(self, user_id: str, embedding_json: str) -> User:
        user = self.db.get(User, user_id)
        user.embedding = embedding_json
        self.db.commit()
        self.db.refresh(user)
        return user

    def list_all(self) -> List[User]:
        return self.db.query(User).all()
