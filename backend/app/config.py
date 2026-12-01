from functools import lru_cache
from pathlib import Path

from pydantic import AnyHttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(RAIZ / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    moodle_url: AnyHttpUrl
    moodle_token: SecretStr
    timezone: str = "America/Santiago"
    batch_size: int = 10
    batch_pause_seconds: float = 1.0
    db_path: str = "api_moodle.db"
    course_cache_ttl: int = 300
    http_timeout: float = 60
    max_cursos_por_job: int = 2000
    # Peticiones a Moodle: máximo por segundo (todas las tareas juntas) y cursos en paralelo.
    rate_limit_por_segundo: float = 4.0
    concurrencia: int = 4
    reintentos: int = 2

    @property
    def base_url(self) -> str:
        return str(self.moodle_url).rstrip("/")

    @property
    def db_file(self) -> str:
        p = Path(self.db_path)
        return str(p if p.is_absolute() else RAIZ / p)


@lru_cache
def get_settings() -> Settings:
    return Settings()
