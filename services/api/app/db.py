"""Kết nối PostgreSQL dùng chung cho các module của control plane.

Thông tin kết nối đọc từ biến môi trường, không ghi trong code.
"""

import os
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, MetaData, create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Session

# Đặt tên cố định cho khoá và ràng buộc để Alembic sinh migration ổn định
# và tên ràng buộc giống nhau trên máy mọi người.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Lớp cha của mọi bảng. Mỗi module khai báo schema Postgres riêng."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def database_url() -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=os.getenv("POSTGRES_USER", "agenthub"),
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        database=os.getenv("POSTGRES_DB", "agenthub"),
    )


@lru_cache
def get_engine() -> Engine:
    return create_engine(database_url(), pool_pre_ping=True)


def get_db() -> Iterator[Session]:
    """Dependency của FastAPI: một Session cho mỗi request. Test thay bằng Session rollback."""
    with Session(get_engine()) as db:
        yield db
