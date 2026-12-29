from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://app:app@localhost:5432/app"
    migration_database_url: str = "postgresql+psycopg://owner:owner@localhost:5432/app"
    redis_url: str = "redis://localhost:6379/0"

    # Links in emails point here (the web app).
    web_url: str = "http://localhost:3000"
    # Local default: Mailpit from docker compose.
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    mail_from: str = "no-reply@localhost"
    # Unset: secure whenever the web app is served over https, so production can't forget it.
    cookie_secure: bool | None = None
    # Parent domain shared by app. and api. in production (ARCHITECTURE §10.1); None = host only.
    cookie_domain: str | None = None

    @model_validator(mode="after")
    def _secure_by_default(self) -> "Settings":
        if self.cookie_secure is None:
            self.cookie_secure = self.web_url.startswith("https://")
        return self


settings = Settings()
