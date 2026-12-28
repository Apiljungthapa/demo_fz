import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import settings

ALGORITHM = "HS256"
# bcrypt only looks at the first 72 bytes; longer passwords are refused at the schema level.
MAX_PASSWORD_BYTES = 72


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    data = password.encode("utf-8")
    if len(data) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(data, password_hash.encode("ascii"))
    except ValueError:
        return False


def create_access_token(admin_id: int) -> tuple[str, datetime, str]:
    """A signed login token, when it ends, and a random CSRF value that is signed inside it."""
    now = datetime.now(UTC)
    expires = now + timedelta(minutes=settings.access_token_expire_minutes)
    csrf = secrets.token_urlsafe(24)
    payload = {"sub": str(admin_id), "iat": int(now.timestamp()), "exp": expires, "type": "access", "csrf": csrf}
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM), expires, csrf


def decode_access_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM], options={"require": ["sub", "exp", "iat"]})
    except jwt.PyJWTError:
        return None
    if payload.get("type") != "access":
        return None
    return payload
