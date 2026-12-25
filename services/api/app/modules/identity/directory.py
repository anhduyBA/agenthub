"""Cửa công khai của Identity cho module khác: tên hiển thị, không lộ email hay mật khẩu."""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import User


def display_names(db: Session, user_ids: Iterable[UUID]) -> dict[UUID, str]:
    rows = db.execute(
        select(User.id, User.display_name).where(User.id.in_(set(user_ids)))
    )
    return dict(rows.all())
