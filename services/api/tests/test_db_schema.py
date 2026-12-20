"""Kiểm tra migration và các ràng buộc DB của bảng."""

import pytest
from alembic import command
from sqlalchemy.exc import IntegrityError

from app.modules.identity.models import User


def make_user(**overrides) -> User:
    values = {
        "email": "an@example.com",
        "password_hash": "not-a-real-hash",
        "role": "end_user",
        "display_name": "An",
    }
    return User(**(values | overrides))


def test_models_match_migrations(engine, alembic_config):
    # Báo lỗi nếu ai sửa model mà quên tạo migration.
    command.check(alembic_config)


def test_user_gets_id_and_created_at(session):
    user = make_user()
    session.add(user)
    session.flush()
    session.refresh(user)
    assert user.id is not None
    assert user.created_at is not None


def test_duplicate_email_is_rejected(session):
    session.add(make_user())
    session.flush()
    session.add(make_user(display_name="An 2"))
    with pytest.raises(IntegrityError, match="uq_users_email"):
        session.flush()


def test_email_must_be_lowercase(session):
    session.add(make_user(email="An@Example.com"))
    with pytest.raises(IntegrityError, match="ck_users_email_lowercase"):
        session.flush()


def test_unknown_role_is_rejected(session):
    session.add(make_user(role="superuser"))
    with pytest.raises(IntegrityError, match="ck_users_role_valid"):
        session.flush()
