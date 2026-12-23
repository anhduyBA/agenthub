"""billing ledger

Revision ID: 6ed8477310a4
Revises: f95eaffbfc66
Create Date: 2026-12-20 23:57:06.460190

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "6ed8477310a4"
down_revision: Union[str, Sequence[str], None] = "f95eaffbfc66"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Trigger viết tay: autogenerate không sinh trigger. Tránh "%" và ":" trong SQL vì
# op.execute coi chúng là tham số.
REJECT_CHANGE_FUNCTION = """
CREATE FUNCTION billing.reject_ledger_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION USING
        MESSAGE = 'billing.' || TG_TABLE_NAME || ' is append-only, '
            || TG_OP || ' is not allowed',
        HINT = 'Ghi them giao dich bu tru thay vi sua hoac xoa.';
END
$$
"""

CHECK_BALANCED_FUNCTION = """
CREATE FUNCTION billing.check_transaction_balanced() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM billing.ledger_entries
        WHERE transaction_id = NEW.transaction_id
        GROUP BY currency
        HAVING sum(CASE WHEN side = 'credit' THEN amount_minor ELSE -amount_minor END) <> 0
    ) THEN
        RAISE EXCEPTION USING
            MESSAGE = 'ledger transaction ' || NEW.transaction_id
                || ' does not balance to zero',
            ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END
$$
"""


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE SCHEMA IF NOT EXISTS billing")
    op.create_table(
        "ledger_transactions",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(kind = 'release') = (reason IS NOT NULL)",
            name=op.f("ck_ledger_transactions_reason_only_for_release"),
        ),
        sa.CheckConstraint(
            "kind IN ('hold', 'capture', 'release')",
            name=op.f("ck_ledger_transactions_kind_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["run.runs.id"], name=op.f("fk_ledger_transactions_run_id_runs")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ledger_transactions")),
        schema="billing",
    )
    # Mỗi run giữ tiền một lần và chốt một lần: capture HOẶC release, không cả hai.
    op.create_index(
        "uq_ledger_transactions_one_hold_per_run",
        "ledger_transactions",
        ["run_id"],
        unique=True,
        schema="billing",
        postgresql_where=sa.text("kind = 'hold'"),
    )
    op.create_index(
        "uq_ledger_transactions_one_settlement_per_run",
        "ledger_transactions",
        ["run_id"],
        unique=True,
        schema="billing",
        postgresql_where=sa.text("kind IN ('capture', 'release')"),
    )
    op.create_table(
        "ledger_entries",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        sa.Column("account", sa.String(length=16), nullable=False),
        sa.Column("side", sa.String(length=6), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.CheckConstraint(
            "account IN ('payer', 'reserved', 'developer', 'platform')",
            name=op.f("ck_ledger_entries_account_valid"),
        ),
        sa.CheckConstraint(
            "currency ~ '^[A-Z]{3}$'", name=op.f("ck_ledger_entries_currency_format")
        ),
        sa.CheckConstraint(
            "side IN ('debit', 'credit')", name=op.f("ck_ledger_entries_side_valid")
        ),
        sa.CheckConstraint(
            "amount_minor > 0", name=op.f("ck_ledger_entries_amount_positive")
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["billing.ledger_transactions.id"],
            name=op.f("fk_ledger_entries_transaction_id_ledger_transactions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ledger_entries")),
        schema="billing",
    )
    op.create_index(
        op.f("ix_billing_ledger_entries_transaction_id"),
        "ledger_entries",
        ["transaction_id"],
        unique=False,
        schema="billing",
    )

    # Chỉ ghi thêm: chặn theo câu lệnh, kể cả câu lệnh không trúng dòng nào.
    op.execute(REJECT_CHANGE_FUNCTION)
    for table in ("ledger_transactions", "ledger_entries"):
        op.execute(
            f"CREATE TRIGGER {table}_append_only"
            f" BEFORE UPDATE OR DELETE OR TRUNCATE ON billing.{table}"
            " FOR EACH STATEMENT EXECUTE FUNCTION billing.reject_ledger_change()"
        )

    # Cân bằng: kiểm tra lúc commit, vì trong lúc ghi từng bút toán tổng chưa về 0.
    op.execute(CHECK_BALANCED_FUNCTION)
    op.execute(
        "CREATE CONSTRAINT TRIGGER ledger_entries_balanced"
        " AFTER INSERT ON billing.ledger_entries"
        " DEFERRABLE INITIALLY DEFERRED"
        " FOR EACH ROW EXECUTE FUNCTION billing.check_transaction_balanced()"
    )


def downgrade() -> None:
    """Downgrade schema."""
    # DROP TABLE xoá luôn trigger của bảng; trigger không chặn DROP.
    op.drop_index(
        op.f("ix_billing_ledger_entries_transaction_id"),
        table_name="ledger_entries",
        schema="billing",
    )
    op.drop_table("ledger_entries", schema="billing")
    op.drop_index(
        "uq_ledger_transactions_one_settlement_per_run",
        table_name="ledger_transactions",
        schema="billing",
    )
    op.drop_index(
        "uq_ledger_transactions_one_hold_per_run",
        table_name="ledger_transactions",
        schema="billing",
    )
    op.drop_table("ledger_transactions", schema="billing")
    op.execute("DROP FUNCTION billing.check_transaction_balanced()")
    op.execute("DROP FUNCTION billing.reject_ledger_change()")
    op.execute("DROP SCHEMA IF EXISTS billing")
