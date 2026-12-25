"""registry agents and versions

Revision ID: 5c2e0a8f5780
Revises: c0536e203eea
Create Date: 2026-12-20 11:27:08.543302

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "5c2e0a8f5780"
down_revision: Union[str, Sequence[str], None] = "c0536e203eea"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE SCHEMA IF NOT EXISTS registry")
    op.create_table(
        "agents",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("developer_user_id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(length=40), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "slug ~ '^[a-z][a-z0-9]*(-[a-z0-9]+)*$'", name=op.f("ck_agents_slug_format")
        ),
        sa.ForeignKeyConstraint(
            ["developer_user_id"],
            ["identity.users.id"],
            name=op.f("fk_agents_developer_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agents")),
        sa.UniqueConstraint("slug", name=op.f("uq_agents_slug")),
        schema="registry",
    )
    op.create_index(
        op.f("ix_registry_agents_developer_user_id"),
        "agents",
        ["developer_user_id"],
        unique=False,
        schema="registry",
    )
    op.create_table(
        "agent_versions",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("agent_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("digest", sa.String(length=71), nullable=False),
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status", sa.String(length=16), server_default="pending", nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "digest ~ '^sha256:[0-9a-f]{64}$'",
            name=op.f("ck_agent_versions_digest_format"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name=op.f("ck_agent_versions_status_valid"),
        ),
        sa.CheckConstraint(
            "version ~ '^(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)$'",
            name=op.f("ck_agent_versions_version_semver"),
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["registry.agents.id"],
            name=op.f("fk_agent_versions_agent_id_agents"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_versions")),
        sa.UniqueConstraint(
            "agent_id", "version", name=op.f("uq_agent_versions_agent_id_version")
        ),
        sa.UniqueConstraint("digest", name=op.f("uq_agent_versions_digest")),
        schema="registry",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("agent_versions", schema="registry")
    op.drop_index(
        op.f("ix_registry_agents_developer_user_id"),
        table_name="agents",
        schema="registry",
    )
    op.drop_table("agents", schema="registry")
    op.execute("DROP SCHEMA IF EXISTS registry")
