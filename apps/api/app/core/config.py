from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://app:app@localhost:5432/app"
    migration_database_url: str = "postgresql+psycopg://owner:owner@localhost:5432/app"
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str = "change-me-local-only"

    # Links in emails point here (the web app).
    web_url: str = "http://localhost:3000"
    # Local default: Mailpit from docker compose.
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    mail_from: str = "no-reply@localhost"
    # True everywhere except local http.
    cookie_secure: bool = False
    # Parent domain shared by app. and api. in production (ARCHITECTURE §10.1); None = host only.
    cookie_domain: str | None = None


settings = Settings()
