from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Local development only; refused once the app is served over https.
_DEV_KEY = "ZGV2LW9ubHktY29udGFjdC1rZXktMzItYnl0ZXMhISE="


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://app:app@localhost:5432/app"
    migration_database_url: str = "postgresql+psycopg://owner:owner@localhost:5432/app"
    # Writes the common bank (rows with tenant_id NULL) and nothing else (DATA_MODEL §2.4).
    shared_database_url: str = "postgresql+psycopg://shared_writer:shared_writer@localhost:5432/app"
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
    # Contact encryption (AES-256-GCM, DATA_MODEL §7): key id → base64 32-byte key. New
    # contacts use contact_key_id; old ids stay listed until their rows are re-encrypted.
    contact_keys: dict[int, str] = {1: _DEV_KEY}
    contact_key_id: int = 1
    # Keyed hash for finding a contact without decrypting (dedupe, suppression).
    contact_hmac_key: str = _DEV_KEY

    # Object storage, S3 API (production: Cloudflare R2). Defaults: SeaweedFS in docker compose.
    s3_endpoint: str = "http://localhost:8333"
    s3_bucket: str = "files"
    s3_access_key: str = "dev-access-key"
    s3_secret_key: str = "dev-secret-key"
    s3_region: str = "auto"

    # Platform LLM key, used when a workspace hasn't added its own (Settings → AI).
    anthropic_api_key: str | None = None
    # Let a workspace point AI calls at a private or local address (its own Ollama server).
    # Unset: allowed only in local development (http), never once served over https.
    llm_allow_private_urls: bool | None = None
    # Daily LLM token cap for a workspace on the platform key, unless identity.quotas sets one.
    llm_daily_tokens: int = 1_000_000

    # Cloudflare Turnstile on the public apply form (PRD §6.7). Unset: rate limits only.
    turnstile_site_key: str | None = None
    turnstile_secret_key: str | None = None

    # Recruiters connect their own mailbox to email candidates (PRD §15). An OAuth app per
    # provider; unset: that provider can't be connected. Redirect URI to register with each:
    # <web_url>/api/mailbox/callback/google (or /microsoft).
    google_client_id: str | None = None
    google_client_secret: str | None = None
    microsoft_client_id: str | None = None
    microsoft_client_secret: str | None = None
    # The local test mailbox sends to Mailpit (smtp_host) and reads replies from its API.
    # Offered only in local development (http), never once served over https.
    mailpit_url: str = "http://localhost:8025"

    @model_validator(mode="after")
    def _secure_by_default(self) -> "Settings":
        if self.cookie_secure is None:
            self.cookie_secure = self.web_url.startswith("https://")
        if self.llm_allow_private_urls is None:
            self.llm_allow_private_urls = not self.web_url.startswith("https://")
        dev = _DEV_KEY in (*self.contact_keys.values(), self.contact_hmac_key)
        if dev and self.web_url.startswith("https://"):
            raise ValueError("set CONTACT_KEYS and CONTACT_HMAC_KEY: the dev keys are public")
        if self.s3_secret_key == "dev-secret-key" and self.web_url.startswith("https://"):
            raise ValueError("set S3_ACCESS_KEY and S3_SECRET_KEY: the dev keys are public")
        if self.contact_key_id not in self.contact_keys:
            raise ValueError("CONTACT_KEY_ID must be one of CONTACT_KEYS")
        return self


settings = Settings()
