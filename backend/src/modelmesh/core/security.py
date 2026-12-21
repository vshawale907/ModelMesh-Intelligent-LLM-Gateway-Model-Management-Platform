"""Cryptographic utilities: Argon2id passwords, JWT tokens, and HMAC-SHA256 API keys."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, cast

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from modelmesh.core.exceptions import AuthenticationError

_password_hasher = PasswordHasher()

TokenType = Literal["access", "refresh"]


@dataclass(frozen=True, slots=True)
class TokenPayload:
    """Validated claims extracted from a ModelMesh JWT."""

    user_id: uuid.UUID
    token_type: TokenType
    jti: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class GeneratedApiKey:
    """Newly generated API key material; plaintext is returned once and never stored."""

    plaintext_key: str
    key_prefix: str
    key_hash: str


def hash_password(password: str) -> str:
    """Hash a plaintext user password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_token(
    *,
    user_id: uuid.UUID,
    token_type: TokenType,
    secret_key: str,
    algorithm: str,
    expires_delta: timedelta,
) -> tuple[str, TokenPayload]:
    """Sign a typed JWT containing subject, unique JTI, type, and UTC expiration."""
    now = datetime.now(tz=UTC)
    expires_at = now + expires_delta
    jti = uuid.uuid4().hex
    claims = {
        "sub": str(user_id),
        "typ": token_type,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded = jwt.encode(claims, secret_key, algorithm=algorithm)
    return encoded, TokenPayload(
        user_id=user_id,
        token_type=token_type,
        jti=jti,
        expires_at=expires_at,
    )


def decode_token(
    token: str,
    *,
    expected_type: TokenType,
    secret_key: str,
    algorithm: str,
) -> TokenPayload:
    """Validate signature, expiration, algorithm, and token type claim."""
    try:
        claims = jwt.decode(
            token,
            secret_key,
            algorithms=[algorithm],
            options={"require": ["sub", "typ", "jti", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError(
            "Authentication token has expired.", code="token_expired"
        ) from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Authentication token is invalid.", code="token_invalid") from exc

    token_type = claims.get("typ")
    if token_type != expected_type:
        raise AuthenticationError("Authentication token type is invalid.", code="token_invalid")

    try:
        user_id = uuid.UUID(str(claims["sub"]))
        expires_at = datetime.fromtimestamp(int(claims["exp"]), tz=UTC)
    except (ValueError, TypeError) as exc:
        raise AuthenticationError("Authentication token claims are invalid.") from exc

    jti = str(claims["jti"])
    if not jti:
        raise AuthenticationError("Authentication token claims are invalid.")

    return TokenPayload(
        user_id=user_id,
        token_type=cast(TokenType, token_type),
        jti=jti,
        expires_at=expires_at,
    )


def hash_api_key(plaintext_key: str, *, hmac_secret: str) -> str:
    """Compute a keyed HMAC-SHA256 hex digest for a developer API key."""
    return hmac.new(
        hmac_secret.encode("utf-8"),
        plaintext_key.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_api_key_hash(plaintext_key: str, stored_hash: str, *, hmac_secret: str) -> bool:
    """Compare an incoming API key against the stored HMAC digest in constant time."""
    candidate = hash_api_key(plaintext_key, hmac_secret=hmac_secret)
    return hmac.compare_digest(candidate, stored_hash)


_API_KEY_FORMAT_RE = re.compile(r"^([a-z0-9]+(?:_[a-z0-9]+)*_[a-f0-9]{8})_([A-Za-z0-9_\-]{16,})$")


def extract_api_key_prefix(plaintext_key: str) -> str | None:
    """Extract the lookup prefix (<prefix>_<8-hex-id>) from a formatted API key."""
    match = _API_KEY_FORMAT_RE.match(plaintext_key.strip())
    if match is None:
        return None
    prefix = match.group(1)
    return prefix if 8 <= len(prefix) <= 32 else None


def mask_api_key_prefix(key_prefix: str) -> str:
    """Produce a safe masked representation for list/display endpoints."""
    return f"{key_prefix}****"


def generate_api_key(*, prefix: str = "mm_live", hmac_secret: str) -> GeneratedApiKey:
    """Generate a CSPRNG developer API key with unique lookup prefix and HMAC hash."""
    cleaned_prefix = prefix.strip().strip("_")
    key_id = secrets.token_hex(4)  # 8 hex chars
    secret_part = secrets.token_hex(32)  # 256-bit entropy, delimiter-free alphanumeric
    key_prefix = f"{cleaned_prefix}_{key_id}"
    plaintext_key = f"{key_prefix}_{secret_part}"
    key_hash = hash_api_key(plaintext_key, hmac_secret=hmac_secret)
    return GeneratedApiKey(
        plaintext_key=plaintext_key,
        key_prefix=key_prefix,
        key_hash=key_hash,
    )
