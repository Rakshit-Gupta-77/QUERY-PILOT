import secrets
import uuid
from datetime import datetime, timedelta, timezone
from enum import Enum

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet

from app.core.config import settings

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


class TokenType(str, Enum):
    ACCESS = "access"
    REFRESH = "refresh"
    EMAIL_VERIFICATION = "email_verification"
    PASSWORD_RESET = "password_reset"
    GITHUB_INSTALL_STATE = "github_install_state"
    SLACK_OAUTH_STATE = "slack_oauth_state"
    AGENT_ENROLLMENT = "agent_enrollment"


def _create_token(subject: str, token_type: TokenType, expires_delta: timedelta, extra_claims: dict | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "type": token_type.value,
        "iat": now,
        "exp": now + expires_delta,
        "jti": str(uuid.uuid4()),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_access_token(user_id: str, extra_claims: dict | None = None) -> str:
    return _create_token(
        user_id,
        TokenType.ACCESS,
        timedelta(minutes=settings.access_token_expire_minutes),
        extra_claims,
    )


def create_refresh_token(user_id: str) -> str:
    return _create_token(user_id, TokenType.REFRESH, timedelta(days=settings.refresh_token_expire_days))


def create_email_verification_token(user_id: str) -> str:
    return _create_token(user_id, TokenType.EMAIL_VERIFICATION, timedelta(hours=24))


def create_password_reset_token(user_id: str) -> str:
    return _create_token(user_id, TokenType.PASSWORD_RESET, timedelta(hours=1))


def create_github_install_state_token(user_id: str, workspace_id: str) -> str:
    return _create_token(
        user_id, TokenType.GITHUB_INSTALL_STATE, timedelta(minutes=15), extra_claims={"workspace_id": workspace_id}
    )


def create_slack_oauth_state_token(user_id: str, workspace_id: str) -> str:
    return _create_token(
        user_id, TokenType.SLACK_OAUTH_STATE, timedelta(minutes=15), extra_claims={"workspace_id": workspace_id}
    )


def create_agent_enrollment_token(user_id: str, *, workspace_id: str, connection_id: str) -> str:
    return _create_token(
        user_id,
        TokenType.AGENT_ENROLLMENT,
        timedelta(hours=1),
        extra_claims={"workspace_id": workspace_id, "connection_id": connection_id},
    )


def decode_token(token: str, expected_type: TokenType) -> dict:
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if payload.get("type") != expected_type.value:
        raise jwt.InvalidTokenError("Unexpected token type")
    return payload


def generate_api_key() -> tuple[str, str, str]:
    """Returns (full_key, prefix, key_hash) - full_key is only shown once."""
    raw = secrets.token_urlsafe(32)
    prefix = raw[:8]
    full_key = f"qp_{raw}"
    key_hash = hash_password(full_key)
    return full_key, prefix, key_hash


def verify_api_key(raw_key: str, key_hash: str) -> bool:
    return verify_password(raw_key, key_hash)


def extract_api_key_prefix(full_key: str) -> str:
    """Mirrors the slicing generate_api_key() used to derive its stored prefix,
    so a presented key can be looked up by prefix before the (slower) Argon2
    verification against the matching row's hash."""
    return full_key[3:11] if full_key.startswith("qp_") else full_key[:8]


def _fernet() -> Fernet:
    if not settings.encryption_key:
        raise RuntimeError("ENCRYPTION_KEY is not configured")
    return Fernet(settings.encryption_key.encode())


def encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt_secret(ciphertext: str) -> str:
    return _fernet().decrypt(ciphertext.encode()).decode()
