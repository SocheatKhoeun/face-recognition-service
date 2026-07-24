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

    # FAISS / matching
    EMBEDDING_DIM: int = 512
    MATCH_THRESHOLD: float = 0.6

    # API auth
    API_KEY: str

    @property
    def database_url(self) -> str:
        return (
            f"mysql+pymysql://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )


settings = Settings()
