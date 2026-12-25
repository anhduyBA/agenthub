"""registry reviews and immutability

Revision ID: 7d1c0e5b9a34
Revises: 42bab79a2132
Create Date: 2026-12-23 14:00:00.000000

Listing lưu trong DB (services/api/REVIEW.md, docs/HANDOFF_M0.md):
- version_reviews: một dòng audit cho mỗi version, chỉ ghi thêm.
- agents và nội dung agent_versions bất biến; trạng thái chỉ đi pending -> approved
  hoặc rejected, và chỉ khi đã có dòng duyệt cùng quyết định.
- idempotency_key cho POST /v1/agents và POST /v1/agents/{id}/versions.

Bảng registry chưa có dữ liệu thật (chưa có API ghi), nên thêm cột NOT NULL trực tiếp.
Trong SQL của op.execute không dùng dấu phần trăm và dấu hai chấm vì op.execute coi
chúng là tham số.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "7d1c0e5b9a34"
down_revision: Union[str, Sequence[str], None] = "42bab79a2132"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

REJECT_CHANGE_FUNCTION = """
CREATE FUNCTION registry.reject_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION USING
        MESSAGE = 'registry.' || TG_TABLE_NAME || ' is immutable, '
            || TG_OP || ' is not allowed',
        HINT = 'Nop version moi thay vi sua hoac xoa.';
END
$$
"""

GUARD_VERSION_FUNCTION = """
CREATE FUNCTION registry.guard_agent_version() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.id IS DISTINCT FROM OLD.id
        OR NEW.agent_id IS DISTINCT FROM OLD.agent_id
        OR NEW.version IS DISTINCT FROM OLD.version
        OR NEW.digest IS DISTINCT FROM OLD.digest
        OR NEW.manifest IS DISTINCT FROM OLD.manifest
        OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
        OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION USING
            ERRCODE = 'check_violation',
            MESSAGE = 'registry.agent_versions content is immutable';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status THEN
        IF OLD.status <> 'pending' THEN
            RAISE EXCEPTION USING
                ERRCODE = 'check_violation',
                MESSAGE = 'registry.agent_versions review decision is final';
        END IF;
        IF NOT EXISTS (
            SELECT 1 FROM registry.version_reviews r
            WHERE r.version_id = NEW.id AND r.decision = NEW.status
        ) THEN
            RAISE EXCEPTION USING
                ERRCODE = 'check_violation',
                MESSAGE = 'registry.agent_versions status change needs a review row';
        END IF;
    END IF;
    RETURN NEW;
END
$$
"""


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "agents",
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        schema="registry",
    )
    op.create_unique_constraint(
        op.f("uq_agents_developer_user_id_idempotency_key"),
        "agents",
        ["developer_user_id", "idempotency_key"],
        schema="registry",
    )
    op.add_column(
        "agent_versions",
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        schema="registry",
    )
    op.create_unique_constraint(
        op.f("uq_agent_versions_agent_id_idempotency_key"),
        "agent_versions",
        ["agent_id", "idempotency_key"],
        schema="registry",
    )
    op.create_table(
        "version_reviews",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("reviewer_user_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        sa.Column(
            "reviewed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "decision IN ('approved', 'rejected')",
            name=op.f("ck_version_reviews_decision_valid"),
        ),
        sa.CheckConstraint(
            r"reason ~ '\S'", name=op.f("ck_version_reviews_reason_not_blank")
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_user_id"],
            ["identity.users.id"],
            name=op.f("fk_version_reviews_reviewer_user_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["registry.agent_versions.id"],
            name=op.f("fk_version_reviews_version_id_agent_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_version_reviews")),
        sa.UniqueConstraint("version_id", name=op.f("uq_version_reviews_version_id")),
        schema="registry",
    )

    op.execute(REJECT_CHANGE_FUNCTION)
    for table in ("agents", "version_reviews"):
        op.execute(
            f"CREATE TRIGGER {table}_immutable"
            f" BEFORE UPDATE OR DELETE OR TRUNCATE ON registry.{table}"
            " FOR EACH STATEMENT EXECUTE FUNCTION registry.reject_change()"
        )
    op.execute(
        "CREATE TRIGGER agent_versions_no_delete"
        " BEFORE DELETE OR TRUNCATE ON registry.agent_versions"
        " FOR EACH STATEMENT EXECUTE FUNCTION registry.reject_change()"
    )
    op.execute(GUARD_VERSION_FUNCTION)
    op.execute(
        "CREATE TRIGGER agent_versions_guard"
        " BEFORE UPDATE ON registry.agent_versions"
        " FOR EACH ROW EXECUTE FUNCTION registry.guard_agent_version()"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TRIGGER agent_versions_guard ON registry.agent_versions")
    op.execute("DROP TRIGGER agent_versions_no_delete ON registry.agent_versions")
    op.execute("DROP TRIGGER agents_immutable ON registry.agents")
    # DROP TABLE xoá luôn trigger version_reviews_immutable của bảng đó.
    op.drop_table("version_reviews", schema="registry")
    op.execute("DROP FUNCTION registry.guard_agent_version()")
    op.execute("DROP FUNCTION registry.reject_change()")
    op.drop_constraint(
        op.f("uq_agent_versions_agent_id_idempotency_key"),
        "agent_versions",
        schema="registry",
        type_="unique",
    )
    op.drop_column("agent_versions", "idempotency_key", schema="registry")
    op.drop_constraint(
        op.f("uq_agents_developer_user_id_idempotency_key"),
        "agents",
        schema="registry",
        type_="unique",
    )
    op.drop_column("agents", "idempotency_key", schema="registry")
