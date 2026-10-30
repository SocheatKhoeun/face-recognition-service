from typing import Dict, List, Literal, Optional
from urllib.parse import quote

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        protected_namespaces=(),
    )

    # Database
    DB_HOST: str = "localhost"
    DB_PORT: int = 3306
    DB_USER: str = "root"
    DB_PASSWORD: str = ""
    DB_NAME: str = "face_embedding"

    # Face recognition model
    MODEL_NAME: str = "buffalo_l"
    DET_SIZE: int = 640
    CTX_ID: int = -1
    # Comma-separated ONNX Runtime providers, in priority order
    ONNX_PROVIDERS: str = "CPUExecutionProvider"

    # FAISS / matching
    EMBEDDING_DIM: int = 512
    MATCH_THRESHOLD: float = 0.6

    # Face liveness (anti-spoofing) on /verify and /embed
    # off = no check; report = result in the response only; enforce = reject non-live faces
    LIVENESS_MODE: Literal["off", "report", "enforce"] = "report"
    LIVENESS_THRESHOLD: float = 0.8  # tune on real client photos (L-004) before enforce
    LIVENESS_MIN_FACE_PX: int = 112
    LIVENESS_MIN_SHARPNESS: float = 60.0  # Laplacian variance of the face resized to 112 px
    LIVENESS_MAX_YAW: float = 0.4  # nose offset from eye midpoint, in eye distances

    # Active liveness: /liveness/sessions — random actions, one short clip per action
    LIVENESS_ACTIVE_ENABLED: bool = True
    # Action pool, comma-separated: blink, turn_left, turn_right, smile, look_up
    LIVENESS_CHALLENGE_ACTIONS: str = "blink,turn_left,turn_right"
    LIVENESS_CHALLENGE_COUNT: int = 0  # actions per session, drawn at random; 0 = all of the pool
    LIVENESS_STEP_MAX_ATTEMPTS: int = 2  # tries per action before the session fails
    # memory = one API process only; redis = shared by several processes / hosts
    LIVENESS_SESSION_STORE: Literal["memory", "redis"] = "memory"
    LIVENESS_SESSION_TTL_SEC: int = 180  # time to finish every step
    LIVENESS_TOKEN_TTL_SEC: int = 60
    LIVENESS_CLIP_MAX_MB: int = 10  # per step clip
    LIVENESS_CLIP_MAX_SEC: float = 5.0  # per step clip
    LIVENESS_CLIP_FPS: float = 15.0  # frames analysed per second of clip
    # How much movement each action needs (tune with the `check` numbers in step results)
    LIVENESS_TURN_YAW: float = 0.2  # nose shift in eye distances (≈ 25°)
    LIVENESS_LOOK_UP: float = 0.1  # nose moves this much closer to the eye line
    LIVENESS_SMILE: float = 1.1  # mouth this many times its starting width
    LIVENESS_VIDEO_MIRRORED: bool = False  # set true if the client uploads selfie video mirrored
    # true = the endpoint only succeeds with a valid liveness_token from an active scan
    LIVENESS_REQUIRE_TOKEN_EMBED: bool = False
    LIVENESS_REQUIRE_TOKEN_VERIFY: bool = False

    # API auth
    API_KEY: str

    # Browser origins allowed to call the API: "*" = any origin (safe enough: auth is the X-API-Key
    # header, not cookies); or a comma-separated list; empty = no CORS headers.
    CORS_ALLOW_ORIGINS: str = "*"
    # Swagger UI (/docs), ReDoc (/redoc) and /openapi.json; false hides all three
    API_DOCS_ENABLED: bool = True

    # Redis — only for LIVENESS_SESSION_STORE=redis
    REDIS_URL: str = "redis://localhost:6379/0"
    # Kept out of the URL so passwords with @ ! : / need no escaping
    REDIS_PASSWORD: str = ""

    @property
    def redis_url(self) -> str:
        """REDIS_URL with REDIS_PASSWORD inserted (URL-encoded) when set."""
        if not self.REDIS_PASSWORD:
            return self.REDIS_URL
        scheme, rest = self.REDIS_URL.split("://", 1)
        rest = rest.rsplit("@", 1)[-1]  # drop any credentials already in the URL
        return f"{scheme}://:{quote(self.REDIS_PASSWORD, safe='')}@{rest}"

    @property
    def cors_allow_origins(self) -> List[str]:
        return [o.strip().rstrip("/") for o in self.CORS_ALLOW_ORIGINS.split(",") if o.strip()]

    @property
    def liveness_challenge_actions(self) -> List[str]:
        return [a.strip() for a in self.LIVENESS_CHALLENGE_ACTIONS.split(",") if a.strip()]

    @property
    def onnx_providers(self) -> List[str]:
        return [p.strip() for p in self.ONNX_PROVIDERS.split(",") if p.strip()]

    @property
    def allowed_video_types(self) -> List[str]:
        return [t.strip().lower() for t in self.ALLOWED_VIDEO_TYPES.split(",") if t.strip()]

    @property
    def database_url(self) -> str:
        return (
            f"mysql+pymysql://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )


settings = Settings()
