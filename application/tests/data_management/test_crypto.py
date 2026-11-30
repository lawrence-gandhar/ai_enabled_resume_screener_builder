import pytest

from app.modules.data_management.security.crypto import AesGcmCipher, DecryptionError

KEY = b"k" * 32


def test_round_trip_hides_the_plain_text():
    cipher = AesGcmCipher({"key-1": KEY}, "key-1")
    sealed = cipher.encrypt("pässword-1", context="conn-a")
    assert "pässword-1" not in sealed.token and sealed.key_id == "key-1"
    assert cipher.decrypt(sealed, context="conn-a") == "pässword-1"


def test_every_encryption_uses_a_new_nonce():
    cipher = AesGcmCipher({"key-1": KEY}, "key-1")
    assert cipher.encrypt("same", context="a").token != cipher.encrypt("same", context="a").token


def test_value_cannot_be_moved_to_another_record():
    cipher = AesGcmCipher({"key-1": KEY}, "key-1")
    with pytest.raises(DecryptionError):
        cipher.decrypt(cipher.encrypt("p", context="conn-a"), context="conn-b")


def test_old_key_still_decrypts_after_rotation():
    old = AesGcmCipher({"key-1": KEY}, "key-1").encrypt("p", context="a")
    rotated = AesGcmCipher({"key-1": KEY, "key-2": b"n" * 32}, "key-2")
    assert rotated.decrypt(old, context="a") == "p"
    assert rotated.encrypt("p", context="a").key_id == "key-2"


@pytest.mark.parametrize("keys", [{"key-2": b"n" * 32}, {"key-1": b"x" * 32}])
def test_missing_or_wrong_key_fails_without_leaking(keys):
    sealed = AesGcmCipher({"key-1": KEY}, "key-1").encrypt("hunter2", context="a")
    with pytest.raises(DecryptionError) as error:
        AesGcmCipher(keys, next(iter(keys))).decrypt(sealed, context="a")
    assert "hunter2" not in str(error.value)
