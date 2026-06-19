from typing import List, Optional

from pydantic import BaseModel


class RegisterResponse(BaseModel):
    message: str
    user_id: str
    embedding: List[float]


class VerifyResponse(BaseModel):
    user_id: Optional[str]
    score: float
    match: bool
