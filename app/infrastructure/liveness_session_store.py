import json
import threading
import time
from typing import Callable, Dict, Optional, Tuple

from app.interfaces.liveness_session_store import LivenessSessionStore


class InMemorySessionStore(LivenessSessionStore):
    """Single-process store. Fine for one API process; use Redis with several workers/hosts."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._data: Dict[str, Tuple[float, dict]] = {}
        self._lock = threading.Lock()
        self._clock = clock

    def _purge(self, now: float) -> None:
        for key in [k for k, (exp, _) in self._data.items() if exp <= now]:
            del self._data[key]

    def put(self, key: str, value: dict, ttl_sec: int) -> None:
        with self._lock:
            now = self._clock()
            self._purge(now)
            self._data[key] = (now + ttl_sec, value)

    def pop(self, key: str) -> Optional[dict]:
        with self._lock:
            self._purge(self._clock())
            item = self._data.pop(key, None)
            return item[1] if item else None


class RedisSessionStore(LivenessSessionStore):
    """Shared store for several API processes. Needs Redis >= 6.2 (GETDEL)."""

    def __init__(self, client, prefix: str = "face:liveness:"):
        self._r = client
        self._prefix = prefix

    @classmethod
    def from_url(cls, url: str) -> "RedisSessionStore":
        import redis

        return cls(redis.Redis.from_url(url, socket_timeout=3, socket_connect_timeout=3))

    def put(self, key: str, value: dict, ttl_sec: int) -> None:
        self._r.set(self._prefix + key, json.dumps(value), ex=ttl_sec)

    def pop(self, key: str) -> Optional[dict]:
        raw = self._r.getdel(self._prefix + key)
        return json.loads(raw) if raw is not None else None
