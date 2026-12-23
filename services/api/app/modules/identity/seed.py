"""Tạo sẵn 3 tài khoản demo cho vòng loại: end_user, developer, admin.

Chạy trong container api (sau `alembic upgrade head`):

    docker compose -f infra/docker-compose.yml --env-file .env exec \
        -e AGENTHUB_SEED_PASSWORD=<mat-khau> api python -m app.modules.identity.seed

Mật khẩu lấy từ biến môi trường, không ghi trong code. Chạy lại không tạo trùng
và không đổi mật khẩu của tài khoản đã có.
"""

import os
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_engine

from .models import User
from .passwords import hash_password

DEMO_ACCOUNTS = (
    ("enduser@agenthub.local", "end_user", "Demo End User"),
    ("developer@agenthub.local", "developer", "Demo Developer"),
    ("admin@agenthub.local", "admin", "Demo Admin"),
)


def seed_accounts(db: Session, password: str) -> list[str]:
    """Tạo các tài khoản demo còn thiếu, trả danh sách email vừa tạo."""
    if not password:
        raise ValueError("Seed password must not be empty")
    emails = [email for email, _, _ in DEMO_ACCOUNTS]
    existing = set(db.scalars(select(User.email).where(User.email.in_(emails))))
    created = []
    for email, role, display_name in DEMO_ACCOUNTS:
        if email in existing:
            continue
        db.add(
            User(
                email=email,
                password_hash=hash_password(password),
                role=role,
                display_name=display_name,
            )
        )
        created.append(email)
    db.flush()
    return created


def main() -> int:
    password = os.environ.get("AGENTHUB_SEED_PASSWORD", "")
    if not password:
        print("Set AGENTHUB_SEED_PASSWORD before seeding.", file=sys.stderr)
        return 1
    with Session(get_engine()) as db, db.begin():
        created = seed_accounts(db, password)
    print(f"Created {len(created)} account(s): {', '.join(created) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
