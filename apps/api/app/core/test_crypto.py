import pytest
from cryptography.exceptions import InvalidTag

from app.core import crypto


def test_round_trip_and_lookup() -> None:
    blob, key_id = crypto.encrypt("email", "asha@example.com")
    assert b"asha" not in blob
    assert crypto.decrypt("email", blob, key_id) == "asha@example.com"
    assert crypto.lookup_hash("email", "a@x.io") == crypto.lookup_hash("email", "a@x.io")
    assert crypto.lookup_hash("email", "a@x.io") != crypto.lookup_hash("phone", "a@x.io")
    with pytest.raises(InvalidTag):  # an email can't be read back as a phone
        crypto.decrypt("phone", blob, key_id)
