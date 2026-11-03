from abc import ABC, abstractmethod
from typing import Optional


class LivenessSessionStore(ABC):
    """Port: short-lived JSON values for liveness sessions and single-use tokens."""

    @abstractmethod
    def put(self, key: str, value: dict, ttl_sec: int) -> None: ...

    @abstractmethod
    def pop(self, key: str) -> Optional[dict]:
        """Atomically read and delete: a value can be taken only once. None if missing/expired."""
        ...
