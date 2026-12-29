from app.core.config import Settings


def test_cookies_are_secure_whenever_the_site_is_https() -> None:
    assert Settings(web_url="https://app.example.com").cookie_secure is True
    assert Settings(web_url="http://localhost:3000").cookie_secure is False
    assert Settings(web_url="https://app.example.com", cookie_secure=False).cookie_secure is False
