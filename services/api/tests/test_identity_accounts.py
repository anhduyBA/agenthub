"""Mật khẩu, tài khoản demo và bảng phiên đăng nhập của module Identity."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.modules.identity.models import LoginSession, User
from app.modules.identity.passwords import hash_password, verify_password
from app.modules.identity.seed import DEMO_ACCOUNTS, passwords_from, seed_accounts


def test_password_hash_is_argon2id_and_verifies():
    password_hash = hash_password("12345")
    assert password_hash.startswith("$argon2id$")
    assert "12345" not in password_hash
    assert verify_password(password_hash, "12345")
    assert not verify_password(password_hash, "12346")


def test_same_password_gets_different_hashes():
    # Mỗi hash có muối riêng: lộ DB cũng không nhận ra ai trùng mật khẩu.
    assert hash_password("12345") != hash_password("12345")


def test_broken_hash_is_rejected_without_error():
    assert not verify_password("not-a-hash", "12345")


def shared(password):
    return passwords_from({"AGENTHUB_SEED_PASSWORD": password})


def test_seed_password_per_role(session):
    environ = {"AGENTHUB_SEED_PASSWORD": "renter", "AGENTHUB_SEED_PASSWORD_ADMIN": "a1"}
    seed_accounts(session, passwords_from(environ))
    hashes = dict(session.execute(select(User.role, User.password_hash)).all())
    assert verify_password(hashes["admin"], "a1")
    assert not verify_password(hashes["admin"], "renter")
    assert verify_password(hashes["end_user"], "renter")


def test_seed_creates_one_account_per_role(session):
    created = seed_accounts(session, shared("demo-password"))
    assert created == [email for email, _, _ in DEMO_ACCOUNTS]
    users = session.scalars(select(User).where(User.email.in_(created))).all()
    assert {user.role for user in users} == {"end_user", "developer", "admin"}
    assert all(verify_password(user.password_hash, "demo-password") for user in users)


def test_seed_again_keeps_existing_accounts_and_passwords(session):
    seed_accounts(session, shared("first-password"))
    assert seed_accounts(session, shared("second-password")) == []
    users = session.scalars(select(User).where(User.email.like("%@agenthub.local")))
    users = users.all()
    assert len(users) == len(DEMO_ACCOUNTS)
    assert all(verify_password(user.password_hash, "first-password") for user in users)


def test_seed_requires_password(session):
    with pytest.raises(ValueError):
        seed_accounts(session, shared(""))
    count = select(func.count()).select_from(User)
    assert session.scalar(count) == 0


def make_session(user, **overrides) -> LoginSession:
    values = {
        "user_id": user.id,
        "token_hash": "a" * 64,
        "expires_at": datetime.now(UTC) + timedelta(hours=12),
    }
    return LoginSession(**(values | overrides))


def test_login_session_is_saved_active(session, renter):
    login = make_session(renter)
    session.add(login)
    session.flush()
    session.refresh(login)
    assert login.revoked_at is None
    assert login.created_at is not None


def test_same_token_hash_twice_is_rejected(session, renter, developer):
    session.add(make_session(renter))
    session.flush()
    session.add(make_session(developer))
    with pytest.raises(IntegrityError, match="uq_sessions_token_hash"):
        session.flush()


@pytest.mark.parametrize("token_hash", ["A" * 64, "a" * 63, "plain-token"])
def test_token_must_be_stored_as_sha256_hex(session, renter, token_hash):
    session.add(make_session(renter, token_hash=token_hash))
    with pytest.raises(IntegrityError, match="ck_sessions_token_hash_format"):
        session.flush()


def test_session_needs_existing_user(session):
    session.add(
        LoginSession(
            user_id=uuid.uuid4(),
            token_hash="a" * 64,
            expires_at=datetime.now(UTC) + timedelta(hours=12),
        )
    )
    with pytest.raises(IntegrityError, match="fk_sessions_user_id_users"):
        session.flush()
