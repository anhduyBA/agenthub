"""Fixture dùng chung cho test của API, chạy trên PostgreSQL thật.

Cần các biến POSTGRES_* như container `test` trong Compose. Test dùng DB riêng
`<POSTGRES_DB>_test`, tự tạo nếu chưa có, nên không đụng dữ liệu dev (ví dụ tài
khoản demo đã seed).
"""

import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

import app.main
import services.api.app.main  # test M0 import app qua đường dẫn này
from app.db import database_url
from app.modules.identity.models import User
from app.modules.registry.models import Agent, AgentVersion
from app.modules.rental.models import Rental
from app.modules.run.models import Run

ALEMBIC_INI = Path(__file__).resolve().parent / "alembic.ini"


@pytest.fixture(scope="session", autouse=True)
def without_lifespan():
    """TestClient không quét lease trên DB dev. test_relay.py chạy server thật."""
    for main in (app.main, services.api.app.main):
        main._with_db = lambda action: None


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    return Config(str(ALEMBIC_INI))


def ensure_test_database() -> URL:
    url = database_url()
    test_url = url.set(database=f"{url.database}_test")
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            exists = connection.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": test_url.database},
            )
            if not exists:
                name = connection.dialect.identifier_preparer.quote(test_url.database)
                connection.execute(text(f"CREATE DATABASE {name}"))
    finally:
        admin.dispose()
    return test_url


@pytest.fixture(scope="session")
def engine(alembic_config):
    engine = create_engine(ensure_test_database(), pool_pre_ping=True)
    alembic_config.attributes["engine"] = engine
    command.upgrade(alembic_config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine):
    """Mỗi test chạy trong một transaction và bị rollback khi xong: DB không bị bẩn."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
            yield db
        transaction.rollback()


def add_user(session, email: str, role: str) -> User:
    user = User(
        email=email,
        password_hash="not-a-real-hash",
        role=role,
        display_name=email.split("@")[0],
    )
    session.add(user)
    session.flush()
    return user


@pytest.fixture
def developer(session) -> User:
    return add_user(session, "dev@example.com", "developer")


@pytest.fixture
def renter(session) -> User:
    return add_user(session, "renter@example.com", "end_user")


@pytest.fixture
def agent_version(session, developer) -> AgentVersion:
    agent = Agent(
        developer_user_id=developer.id,
        slug="fixture-agent",
        idempotency_key=uuid.uuid4(),
    )
    session.add(agent)
    session.flush()
    version = AgentVersion(
        agent_id=agent.id,
        version="1.0.0",
        digest="sha256:" + "f" * 64,
        manifest={"metadata": {"slug": "fixture-agent", "version": "1.0.0"}},
        status="approved",
        idempotency_key=uuid.uuid4(),
    )
    session.add(version)
    session.flush()
    return version


@pytest.fixture
def rental(session, renter, agent_version) -> Rental:
    rental = Rental(
        renter_user_id=renter.id,
        agent_version_id=agent_version.id,
        agent_version_digest=agent_version.digest,
        plan_id="per_run_v1",
        price_mode="per_successful_run",
        price_amount_minor=500,
        currency="USD",
        fee_bps=1500,
        disclosures={"developerCanReadTaskData": True, "dataRetentionDaysOnHost": 0},
        scopes=[],
        idempotency_key=uuid.uuid4(),
        request_hash="0" * 64,
    )
    session.add(rental)
    session.flush()
    return rental


@pytest.fixture
def run(session, rental) -> Run:
    run = Run(
        rental_id=rental.id,
        renter_user_id=rental.renter_user_id,
        idempotency_key="fixture-run",
    )
    session.add(run)
    session.flush()
    return run
