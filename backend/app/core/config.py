from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[3]
DATA_DIR = BASE_DIR / "data"
GENERATED_DATA_DIR = DATA_DIR / "generated"
DOCUMENTS_DIR = DATA_DIR / "documents"
CHROMA_DIR = DATA_DIR / "chroma"


class Settings(BaseSettings):
    app_name: str = "Rule Whisperer"
    app_env: str = "development"
    database_url: str = f"sqlite:///{(DATA_DIR / 'rule_whisperer.db').as_posix()}"

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3.5:2b"
    ollama_embed_model: str = "nomic-embed-text"
    ollama_timeout_seconds: int = 180
    rag_min_similarity: float = 0.25

    default_user: str = "analyst@rulewhisperer.local"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
