"""rental rentals and run runs

Revision ID: f95eaffbfc66
Revises: 5c2e0a8f5780
Create Date: 2026-12-20 11:32:09.341807

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f95eaffbfc66"
down_revision: Union[str, Sequence[str], None] = "5c2e0a8f5780"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE SCHEMA IF NOT EXISTS rental")
    op.execute("CREATE SCHEMA IF NOT EXISTS run")
    op.create_table(
        "rentals",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("renter_user_id", sa.Uuid(), nullable=False),
        sa.Column("agent_version_id", sa.Uuid(), nullable=False),
        sa.Column("agent_version_digest", sa.String(length=71), nullable=False),
        sa.Column("price_amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("fee_bps", sa.Integer(), nullable=False),
        sa.Column(
            "disclosure_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column(
            "status", sa.String(length=16), server_default="active", nullable=False
        ),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "agent_version_digest ~ '^sha256:[0-9a-f]{64}$'",
            name=op.f("ck_rentals_digest_format"),
        ),
        sa.CheckConstraint(
            "currency ~ '^[A-Z]{3}$'", name=op.f("ck_rentals_currency_format")
        ),
        sa.CheckConstraint(
            "status IN ('active', 'ended')", name=op.f("ck_rentals_status_valid")
        ),
        sa.CheckConstraint(
            "fee_bps BETWEEN 0 AND 10000", name=op.f("ck_rentals_fee_bps_range")
        ),
        sa.CheckConstraint(
            "price_amount_minor > 0", name=op.f("ck_rentals_price_positive")
        ),
        sa.ForeignKeyConstraint(
            ["agent_version_id"],
            ["registry.agent_versions.id"],
            name=op.f("fk_rentals_agent_version_id_agent_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["renter_user_id"],
            ["identity.users.id"],
            name=op.f("fk_rentals_renter_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rentals")),
        sa.UniqueConstraint(
            "renter_user_id",
            "idempotency_key",
            name=op.f("uq_rentals_renter_user_id_idempotency_key"),
        ),
        schema="rental",
    )
    op.create_table(
        "runs",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("rental_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status", sa.String(length=16), server_default="created", nullable=False
        ),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('created', 'offered', 'accepted', 'running', 'succeeded', 'failed', 'cancelled', 'timed_out', 'unavailable', 'interrupted')",
            name=op.f("ck_runs_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["rental_id"], ["rental.rentals.id"], name=op.f("fk_runs_rental_id_rentals")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runs")),
        sa.UniqueConstraint(
            "rental_id",
            "idempotency_key",
            name=op.f("uq_runs_rental_id_idempotency_key"),
        ),
        schema="run",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("runs", schema="run")
    op.drop_table("rentals", schema="rental")
    op.execute("DROP SCHEMA IF EXISTS run")
    op.execute("DROP SCHEMA IF EXISTS rental")
