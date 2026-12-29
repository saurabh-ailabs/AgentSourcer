"""Contact and secret encryption (DATA_MODEL §7, §15): AES-256-GCM with a key id, and an HMAC
for lookups. Secrets (a workspace's LLM key) use the same keys with their own kind.

Only the bank module stores contacts; it decrypts one only for a candidate in a pipeline and a
user with contacts.view (CLAUDE.md).
"""

import base64
import hashlib
import hmac
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings


def _key(key_id: int) -> bytes:
    return base64.b64decode(settings.contact_keys[key_id])


def encrypt(kind: str, value: str) -> tuple[bytes, int]:
    """Returns (nonce + ciphertext, key id). The kind is bound in, so an email can't pass as
    a phone."""
    nonce = os.urandom(12)
    key_id = settings.contact_key_id
    return nonce + AESGCM(_key(key_id)).encrypt(nonce, value.encode(), kind.encode()), key_id


def decrypt(kind: str, blob: bytes, key_id: int) -> str:
    return AESGCM(_key(key_id)).decrypt(blob[:12], blob[12:], kind.encode()).decode()


def lookup_hash(kind: str, normalized: str) -> bytes:
    """Same value, same hash: finds a contact without decrypting. Normalise first."""
    key = base64.b64decode(settings.contact_hmac_key)
    return hmac.new(key, f"{kind}:{normalized}".encode(), hashlib.sha256).digest()
