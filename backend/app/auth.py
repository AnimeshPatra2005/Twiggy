"""Sign-up, log-in and bearer tokens (M1, D23).

- Passwords: scrypt (memory-hard, Python standard library) with a random salt per user.
- Tokens: 32 random bytes, shown to the user once. Only their SHA-256 hash is stored,
  so a database leak does not leak usable tokens.
- The same token authenticates the REST API, Genie and the MCP server (/mcp).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta

from fastapi import Depends, Header, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import ApiToken, User, as_utc, get_db, utcnow

_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    _, salt_hex, digest_hex = stored.split("$")
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), **_SCRYPT)
    return hmac.compare_digest(digest.hex(), digest_hex)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user: User, kind: str = "session") -> str:
    token = f"twg_{secrets.token_urlsafe(32)}"
    db.add(ApiToken(
        user_id=user.id, token_hash=_token_hash(token), kind=kind,
        expires_at=utcnow() + timedelta(days=settings.session_token_days),
    ))
    db.commit()
    return token


def user_for_token(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    row = db.scalar(select(ApiToken).where(ApiToken.token_hash == _token_hash(token)))
    if row is None or as_utc(row.expires_at) < utcnow():
        return None
    return db.get(User, row.user_id)


def revoke_token(db: Session, token: str) -> None:
    row = db.scalar(select(ApiToken).where(ApiToken.token_hash == _token_hash(token)))
    if row:
        db.delete(row)
        db.commit()


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def current_user(
    authorization: str | None = Header(default=None),
    token: str | None = Query(default=None, description="Only for SSE streams, where browsers can't set headers"),
    db: Session = Depends(get_db),
) -> User:
    user = user_for_token(db, _bearer(authorization) or token)
    if user is None:
        raise HTTPException(status_code=401, detail="Missing or invalid bearer token",
                            headers={"WWW-Authenticate": "Bearer"})
    return user


# ---------------------------------------------------------- tiny rate limiter

class RateLimiter:
    """In-memory sliding window per key (fine for one container; documented as such)."""

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.per_minute:
            raise HTTPException(status_code=429, detail="Too many requests, try again in a minute")
        q.append(now)


eval_token_limiter = RateLimiter(settings.eval_token_rate_per_minute)
login_limiter = RateLimiter(20)


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")
