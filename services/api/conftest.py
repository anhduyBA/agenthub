"""Fixture dùng chung cho test của API, chạy trên PostgreSQL thật.

Cần các biến POSTGRES_* như container `test` trong Compose.
"""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from app.db import get_engine

ALEMBIC_INI = Path(__file__).resolve().parent / "alembic.ini"


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    return Config(str(ALEMBIC_INI))


@pytest.fixture(scope="session")
def engine(alembic_config):
    command.upgrade(alembic_config, "head")
    return get_engine()


@pytest.fixture
def session(engine):
    """Mỗi test chạy trong một transaction và bị rollback khi xong: DB không bị bẩn."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
            yield db
        transaction.rollback()
