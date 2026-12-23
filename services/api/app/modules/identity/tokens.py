"""Cấp và kiểm tra access token. DB chỉ giữ sha256 của token, không giữ token gốc."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import LoginSession, User

TOKEN_TTL = timedelta(hours=12)


def hash_token(token: str) -> str:
    # Token đã là 256 bit ngẫu nhiên nên sha256 là đủ, không cần Argon2 như mật khẩu.
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(
        LoginSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=datetime.now(UTC) + TOKEN_TTL,
        )
    )
    return token


def find_account(db: Session, token: str) -> User | None:
    """Tài khoản của token còn hạn và chưa bị thu hồi; ngược lại trả None."""
    return db.scalar(
        select(User)
        .join(LoginSession, LoginSession.user_id == User.id)
        .where(
            LoginSession.token_hash == hash_token(token),
            LoginSession.revoked_at.is_(None),
            LoginSession.expires_at > datetime.now(UTC),
        )
    )
