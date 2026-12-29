import base64
from typing import Any

import pytest

from app.core.config import Settings

KEY = base64.b64encode(b"k" * 32).decode()
PROD: dict[str, Any] = {"web_url": "https://app.example.com", "contact_keys": {1: KEY},
                        "contact_hmac_key": KEY, "s3_access_key": "a", "s3_secret_key": "b"}


def test_cookies_are_secure_whenever_the_site_is_https() -> None:
    assert Settings(**PROD).cookie_secure is True
    assert Settings(web_url="http://localhost:3000").cookie_secure is False
    assert Settings(**PROD, cookie_secure=False).cookie_secure is False


def test_production_refuses_the_dev_contact_keys() -> None:
    with pytest.raises(ValueError, match="dev keys"):
        Settings(web_url="https://app.example.com")
    with pytest.raises(ValueError, match="CONTACT_KEY_ID"):
        Settings(**PROD, contact_key_id=2)
    with pytest.raises(ValueError, match="S3_SECRET_KEY"):
        Settings(**{**PROD, "s3_secret_key": "dev-secret-key"})
