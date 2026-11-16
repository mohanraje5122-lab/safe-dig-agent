"""Password hashing, access tokens and secret encryption."""
from __future__ import annotations

import base64
import hashlib
import secrets
import string
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_prehash(password), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_prehash(password), hashed.encode())
    except ValueError:
        return False


def _prehash(password: str) -> bytes:
    # bcrypt rejects input over 72 bytes. A digest removes that limit safely.
    return base64.b64encode(hashlib.sha256(password.encode()).digest())


def generate_password(length: int = 16) -> str:
    """A random password that always satisfies the complexity policy."""
    pools = [string.ascii_uppercase, string.ascii_lowercase, string.digits, "!@#$%*-_"]
    chars = [secrets.choice(pool) for pool in pools]
    chars += [secrets.choice("".join(pools)) for _ in range(length - len(chars))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def password_problem(password: str) -> str | None:
    if len(password) < 10:
        return "Password must be at least 10 characters."
    checks = [any(c.isupper() for c in password), any(c.islower() for c in password), any(c.isdigit() for c in password)]
    if not all(checks):
        return "Password must include upper case, lower case and a number."
    return None


def create_token(user_id: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    claims = {"sub": user_id, "iat": now, "exp": now + timedelta(minutes=settings.jwt_expire_minutes)}
    return jwt.encode(claims, settings.jwt_secret, algorithm=_ALGORITHM)


def decode_token(token: str) -> str | None:
    try:
        return jwt.decode(token, get_settings().jwt_secret, algorithms=[_ALGORITHM])["sub"]
    except jwt.PyJWTError:
        return None


class SecretBox:
    """Encrypts credentials at rest with the master key held outside the database."""

    def __init__(self, master_key: str | None = None):
        key = master_key or get_settings().app_master_key
        if not key:
            raise RuntimeError("APP_MASTER_KEY is not set. Run scripts/setup_env.py first.")
        self._fernet = Fernet(key.encode())

    def encrypt(self, plain: str) -> str:
        return self._fernet.encrypt(plain.encode()).decode()

    def decrypt(self, cipher: str | None) -> str | None:
        if not cipher:
            return None
        try:
            return self._fernet.decrypt(cipher.encode()).decode()
        except InvalidToken as exc:
            raise RuntimeError("A stored secret could not be decrypted. Was APP_MASTER_KEY changed?") from exc
