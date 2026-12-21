"""Unit tests for Argon2id passwords, JWT signing/validation, and HMAC API keys."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from modelmesh.core.exceptions import AuthenticationError
from modelmesh.core.security import (
    create_token,
    decode_token,
    extract_api_key_prefix,
    generate_api_key,
    hash_password,
    mask_api_key_prefix,
    verify_api_key_hash,
    verify_password,
)


def test_argon2id_password_hash_and_verify() -> None:
    hashed = hash_password("StrongHorseBatteryStaple!2026")
    assert hashed.startswith("$argon2id$")
    assert verify_password("StrongHorseBatteryStaple!2026", hashed) is True
    assert verify_password("wrong-password", hashed) is False
    assert verify_password("anything", "not-a-valid-hash") is False


def test_jwt_create_decode_and_type_enforcement() -> None:
    user_id = uuid.uuid4()
    secret = "s" * 48
    token, payload = create_token(
        user_id=user_id,
        token_type="access",
        secret_key=secret,
        algorithm="HS256",
        expires_delta=timedelta(minutes=5),
    )
    decoded = decode_token(token, expected_type="access", secret_key=secret, algorithm="HS256")
    assert decoded.user_id == user_id
    assert decoded.jti == payload.jti
    assert decoded.token_type == "access"

    with pytest.raises(AuthenticationError, match="type"):
        decode_token(token, expected_type="refresh", secret_key=secret, algorithm="HS256")

    with pytest.raises(AuthenticationError, match="invalid"):
        decode_token(token, expected_type="access", secret_key="wrong" * 12, algorithm="HS256")


def test_jwt_expired_token_rejected() -> None:
    secret = "s" * 48
    token, _ = create_token(
        user_id=uuid.uuid4(),
        token_type="access",
        secret_key=secret,
        algorithm="HS256",
        expires_delta=timedelta(seconds=-10),
    )
    with pytest.raises(AuthenticationError, match="expired"):
        decode_token(token, expected_type="access", secret_key=secret, algorithm="HS256")


def test_api_key_generation_hmac_and_masking() -> None:
    secret = "h" * 48
    generated = generate_api_key(prefix="mm_live", hmac_secret=secret)

    assert generated.plaintext_key.startswith(f"{generated.key_prefix}_")
    assert len(generated.key_hash) == 64
    assert generated.plaintext_key not in generated.key_hash
    assert extract_api_key_prefix(generated.plaintext_key) == generated.key_prefix
    assert (
        extract_api_key_prefix("mm_live_714fd098_dmv3aEnpbgYVtYCbTsU6NWcXBOe87DsgB0tJ-fC_6AY")
        == "mm_live_714fd098"
    )
    assert extract_api_key_prefix("bad_key") is None
    assert mask_api_key_prefix(generated.key_prefix) == f"{generated.key_prefix}****"

    assert verify_api_key_hash(generated.plaintext_key, generated.key_hash, hmac_secret=secret)
    assert not verify_api_key_hash(
        generated.plaintext_key + "x",
        generated.key_hash,
        hmac_secret=secret,
    )
    assert not verify_api_key_hash(
        generated.plaintext_key,
        generated.key_hash,
        hmac_secret="other" * 12,
    )
