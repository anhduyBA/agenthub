"""Cửa công khai của Host cho module Run và cho phiên WSS."""

import hashlib
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Host


def hash_secret(value: str) -> str:
    # Mã và token đều sinh ngẫu nhiên, không phải mật khẩu người dùng đặt.
    return hashlib.sha256(value.encode()).hexdigest()


def host_by_token(db: Session, token: str) -> Host | None:
    return db.scalar(select(Host).where(Host.device_token_hash == hash_secret(token)))


def lock_live_host(db: Session, host_id: UUID) -> bool:
    """Khoá dòng host tới hết transaction để đếm chỗ trống và chặn đua với thu hồi."""
    host = db.scalar(
        select(Host)
        .where(Host.id == host_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return host is not None and host.revoked_at is None
