from sqlalchemy import Column, String, Text

from app.infrastructure.database import Base


class User(Base):
    """Maps to the existing `users` table (id PRIMARY KEY, embedding JSON text)."""

    __tablename__ = "users"

    id = Column(String(255), primary_key=True, index=True)
    embedding = Column(Text, nullable=False)
