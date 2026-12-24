"""Alembic: một chuỗi migration cho mọi module của control plane.

URL kết nối lấy từ app.db (biến môi trường), không đặt trong alembic.ini.
"""

from logging.config import fileConfig

from alembic import context

from app.db import Base, database_url, get_engine

# Import model của từng module để Base.metadata biết đủ các bảng.
from app.modules.billing import models as _billing  # noqa: F401
from app.modules.host import models as _host  # noqa: F401
from app.modules.identity import models as _identity  # noqa: F401
from app.modules.registry import models as _registry  # noqa: F401
from app.modules.rental import models as _rental  # noqa: F401
from app.modules.run import models as _run  # noqa: F401

config = context.config

if config.config_file_name is not None:
    # Không tắt logger đã có (ví dụ log audit của ledger) khi chạy migration trong app/test.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Chỉ in SQL ra màn hình (alembic upgrade head --sql) để xem trước."""
    context.configure(
        url=database_url().render_as_string(hide_password=False),
        target_metadata=target_metadata,
        include_schemas=True,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Test truyền engine của DB test qua config.attributes; app dùng engine thật.
    engine = config.attributes.get("engine") or get_engine()
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_schemas=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
