"""billing ledger entry line

Revision ID: 42bab79a2132
Revises: ec583d15526f
Create Date: 2026-12-23 10:00:00.000000

Thứ tự dòng trong một bút toán. Bảng chưa có dữ liệu ở môi trường nào (chưa có code ghi
sổ), nên thêm cột NOT NULL không cần giá trị mặc định.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "42bab79a2132"
down_revision: Union[str, Sequence[str], None] = "ec583d15526f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "ledger_entries",
        sa.Column("line", sa.SmallInteger(), nullable=False),
        schema="billing",
    )
    op.create_check_constraint(
        op.f("ck_ledger_entries_line_positive"),
        "ledger_entries",
        "line >= 1",
        schema="billing",
    )
    op.create_unique_constraint(
        op.f("uq_ledger_entries_transaction_id_line"),
        "ledger_entries",
        ["transaction_id", "line"],
        schema="billing",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        op.f("uq_ledger_entries_transaction_id_line"),
        "ledger_entries",
        schema="billing",
        type_="unique",
    )
    op.drop_constraint(
        op.f("ck_ledger_entries_line_positive"),
        "ledger_entries",
        schema="billing",
        type_="check",
    )
    op.drop_column("ledger_entries", "line", schema="billing")
