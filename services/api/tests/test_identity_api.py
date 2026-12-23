"""API đăng nhập và token thật: login, me, và user A không đọc được dữ liệu của B."""

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app.db import get_db
from app.main import app
from app.modules.identity.models import LoginSession, User
from app.modules.identity.passwords import hash_password
from app.modules.identity.tokens import issue_token
from app.modules.ledger import Ledger, MemoryRepository, RentalSnapshot
from app.modules.ledger.routes import get_ledger
from scripts.e2e.scenario1 import SPEC, validator

SESSION = validator(SPEC.as_uri() + "#/components/schemas/Session")
ACCOUNT = validator(SPEC.as_uri() + "#/components/schemas/Account")
PASSWORD = "correct horse battery"


@pytest.fixture(scope="module")
def password_hash() -> str:
    # Argon2 chậm có chủ đích, nên chỉ hash một lần cho cả file test.
    return hash_password(PASSWORD)


@pytest.fixture
def users(session, password_hash) -> dict[str, User]:
    users = {
        name: User(
            email=f"{name}@test.local",
            password_hash=password_hash,
            role=role,
            display_name=name.title(),
        )
        for name, role in [
            ("alice", "end_user"),
            ("bob", "end_user"),
            ("dev", "developer"),
            ("admin", "admin"),
        ]
    }
    session.add_all(users.values())
    session.flush()
    return users


@pytest.fixture
def client(session):
    app.dependency_overrides[get_db] = lambda: session
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


def login(client, email, password=PASSWORD, key=None):
    return client.post(
        "/v1/auth/login",
        headers={"Idempotency-Key": key or str(uuid4())},
        json={"email": email, "password": password},
    )


def bearer(session, user) -> dict[str, str]:
    token = issue_token(session, user)
    session.flush()
    return {"Authorization": f"Bearer {token}"}


def test_login_returns_contract_session(client, session, users):
    response = login(client, "alice@test.local")

    assert response.status_code == 200
    body = response.json()
    SESSION.validate(body)
    assert body["account"] == {
        "user_id": str(users["alice"].id),
        "role": "end_user",
        "display_name": "Alice",
    }
    # DB chỉ có sha256 của token, không có token gốc.
    token_hash = session.scalar(select(LoginSession.token_hash))
    assert token_hash == hashlib.sha256(body["access_token"].encode()).hexdigest()


def test_login_ignores_email_case_and_spaces(client, users):
    assert login(client, "  Alice@Test.LOCAL ").status_code == 200


def test_wrong_password_and_unknown_email_look_the_same(client, session, users):
    wrong = login(client, "alice@test.local", "wrong password")
    unknown = login(client, "nobody@test.local")

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["code"] == "unauthorized"
    assert session.scalar(select(func.count()).select_from(LoginSession)) == 0


@pytest.mark.parametrize(
    "headers,body",
    [
        ({}, {"email": "alice@test.local", "password": PASSWORD}),
        (
            {"Idempotency-Key": "abc"},
            {"email": "alice@test.local", "password": PASSWORD},
        ),
        (
            {"Idempotency-Key": str(uuid4())},
            {"email": "alice@test.local", "password": ""},
        ),
        (
            {"Idempotency-Key": str(uuid4())},
            {"email": "alice@test.local", "password": PASSWORD, "role": "admin"},
        ),
    ],
    ids=["no-key", "bad-key", "empty-password", "extra-field"],
)
def test_login_rejects_bad_requests(client, users, headers, body):
    response = client.post("/v1/auth/login", headers=headers, json=body)

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"


def test_each_login_issues_a_new_token(client, users):
    key = str(uuid4())
    first = login(client, "alice@test.local", key=key).json()["access_token"]
    second = login(client, "alice@test.local", key=key).json()["access_token"]

    assert first != second
    for token in (first, second):
        me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200


def test_me_returns_own_account(client, users):
    token = login(client, "dev@test.local").json()["access_token"]
    response = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    ACCOUNT.validate(response.json())
    assert response.json()["user_id"] == str(users["dev"].id)
    assert response.json()["role"] == "developer"


@pytest.mark.parametrize("case", ["missing", "basic", "garbage", "revoked", "expired"])
def test_me_rejects_dead_credentials(client, session, users, case):
    headers = bearer(session, users["alice"])
    stale = select(LoginSession.id).scalar_subquery()
    if case == "missing":
        headers = {}
    elif case == "basic":
        headers = {"Authorization": headers["Authorization"].replace("Bearer", "Basic")}
    elif case == "garbage":
        headers = {"Authorization": "Bearer not-a-token"}
    elif case == "revoked":
        session.execute(
            update(LoginSession)
            .where(LoginSession.id == stale)
            .values(revoked_at=func.now())
        )
    else:
        past = datetime.now(UTC) - timedelta(minutes=1)
        session.execute(
            update(LoginSession).where(LoginSession.id == stale).values(expires_at=past)
        )

    response = client.get("/v1/auth/me", headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


@pytest.fixture
def journal(users):
    """Run của alice đã capture, tiền về dev. Ledger bộ nhớ: test này chỉ kiểm quyền."""
    ledger = Ledger(MemoryRepository())
    run_id = uuid4()
    terms = RentalSnapshot(
        uuid4(), users["alice"].id, users["dev"].id, "USD", 500, 1500
    )
    ledger.hold(run_id, terms)
    ledger.capture(run_id)
    app.dependency_overrides[get_ledger] = lambda: ledger
    yield f"/v1/ledger?run_id={run_id}"
    app.dependency_overrides.pop(get_ledger, None)


def test_user_cannot_read_another_users_ledger(client, session, users, journal):
    own = client.get(journal, headers=bearer(session, users["alice"]))
    foreign = client.get(journal, headers=bearer(session, users["bob"]))
    missing = client.get(
        f"/v1/ledger?run_id={uuid4()}", headers=bearer(session, users["bob"])
    )

    assert own.status_code == 200
    assert own.json()[0]["kind"] == "hold"
    # Không lộ là run có tồn tại: run của người khác trả lời y như run không có.
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()


def test_earnings_follow_the_token_role(client, session, users, journal):
    dev = client.get("/v1/earnings", headers=bearer(session, users["dev"]))
    alice = client.get("/v1/earnings", headers=bearer(session, users["alice"]))

    assert dev.status_code == 200
    assert dev.json() == [
        {
            "currency": "USD",
            "gross_minor": 500,
            "platform_fee_minor": 75,
            "developer_share_minor": 425,
            "provider_fee_minor": 0,
        }
    ]
    assert alice.status_code == 403


def test_admin_queue_needs_an_admin_token(client, session, users):
    alice = client.get("/v1/admin/versions", headers=bearer(session, users["alice"]))
    admin = client.get("/v1/admin/versions", headers=bearer(session, users["admin"]))

    assert alice.status_code == 403
    assert admin.status_code == 200
