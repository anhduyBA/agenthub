"""host relay, run dispatch, immutable rental terms

Revision ID: a4c81f0d7e52
Revises: 7d1c0e5b9a34
Create Date: 2026-12-24 11:00:00

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a4c81f0d7e52"
down_revision: Union[str, Sequence[str], None] = "7d1c0e5b9a34"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TIMESTAMP = sa.DateTime(timezone=True)
ACTIVE = "status IN ('offered', 'accepted', 'running')"

# Tiền đã giữ được chốt theo điều khoản đọc lại từ rental, nên điều khoản và liên kết
# run -> rental không được đổi sau khi tạo. Chỉ trạng thái được đổi.
GUARD_RENTAL = """
CREATE FUNCTION rental.guard_rental() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (to_jsonb(NEW) - 'status' - 'payment_status')
        IS DISTINCT FROM (to_jsonb(OLD) - 'status' - 'payment_status') THEN
        RAISE EXCEPTION USING
            ERRCODE = 'check_violation',
            MESSAGE = 'rental.rentals terms are immutable';
    END IF;
    RETURN NEW;
END
$$
"""
GUARD_RUN = """
CREATE FUNCTION run.guard_run() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.id IS DISTINCT FROM OLD.id
        OR NEW.rental_id IS DISTINCT FROM OLD.rental_id
        OR NEW.renter_user_id IS DISTINCT FROM OLD.renter_user_id THEN
        RAISE EXCEPTION USING
            ERRCODE = 'check_violation',
            MESSAGE = 'run.runs ownership is immutable';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND OLD.status IN (
        'succeeded', 'failed', 'cancelled', 'timed_out', 'unavailable', 'interrupted'
    ) THEN
        RAISE EXCEPTION USING
            ERRCODE = 'check_violation',
            MESSAGE = 'run.runs terminal state is final';
    END IF;
    RETURN NEW;
END
$$
"""


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE SCHEMA IF NOT EXISTS host")
    op.create_table(
        "hosts",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("developer_user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("device_token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "paired_at", TIMESTAMP, server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("revoked_at", TIMESTAMP, nullable=True),
        sa.CheckConstraint(
            "device_token_hash ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_hosts_token_hash_format"),
        ),
        sa.CheckConstraint(r"name ~ '\S'", name=op.f("ck_hosts_name_not_blank")),
        sa.ForeignKeyConstraint(
            ["developer_user_id"],
            ["identity.users.id"],
            name=op.f("fk_hosts_developer_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_hosts")),
        sa.UniqueConstraint(
            "device_token_hash", name=op.f("uq_hosts_device_token_hash")
        ),
        schema="host",
    )
    op.create_index(
        op.f("ix_host_hosts_developer_user_id"),
        "hosts",
        ["developer_user_id"],
        schema="host",
    )
    op.create_table(
        "pairing_codes",
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("developer_user_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", TIMESTAMP, nullable=False),
        sa.Column("used_at", TIMESTAMP, nullable=True),
        sa.ForeignKeyConstraint(
            ["developer_user_id"],
            ["identity.users.id"],
            name=op.f("fk_pairing_codes_developer_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("code_hash", name=op.f("pk_pairing_codes")),
        schema="host",
    )
    op.create_index(
        op.f("ix_host_pairing_codes_developer_user_id"),
        "pairing_codes",
        ["developer_user_id"],
        schema="host",
    )

    op.add_column(
        "rentals",
        sa.Column(
            "cancel_charge_percent", sa.Integer(), server_default="50", nullable=False
        ),
        schema="rental",
    )
    op.create_check_constraint(
        op.f("ck_rentals_cancel_charge_percent_range"),
        "rentals",
        "cancel_charge_percent BETWEEN 0 AND 100",
        schema="rental",
    )

    # Số thứ tự nộp. Dòng có sẵn được đánh số lại theo created_at.
    op.add_column(
        "agent_versions",
        sa.Column("submission_no", sa.BigInteger(), nullable=True),
        schema="registry",
    )
    op.execute(
        "UPDATE registry.agent_versions v SET submission_no = o.n FROM ("
        " SELECT id, row_number() OVER (ORDER BY created_at, id) AS n"
        " FROM registry.agent_versions) o WHERE o.id = v.id"
    )
    op.alter_column(
        "agent_versions", "submission_no", nullable=False, schema="registry"
    )
    op.execute(
        "ALTER TABLE registry.agent_versions"
        " ALTER COLUMN submission_no ADD GENERATED ALWAYS AS IDENTITY"
    )
    op.execute(
        "SELECT setval(pg_get_serial_sequence('registry.agent_versions',"
        " 'submission_no'), (SELECT coalesce(max(submission_no), 0) + 1"
        " FROM registry.agent_versions), false)"
    )

    for column in (
        sa.Column("renter_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "payment_status",
            sa.String(length=16),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("request_hash", sa.String(length=64), nullable=True),
        sa.Column("response", postgresql.JSONB(), nullable=True),
        sa.Column("agent_version_digest", sa.String(length=71), nullable=True),
        sa.Column("host_id", sa.Uuid(), nullable=True),
        sa.Column("host_session_id", sa.Uuid(), nullable=True),
        sa.Column("lease_id", sa.Uuid(), nullable=True),
        sa.Column("offer_expires_at", TIMESTAMP, nullable=True),
        sa.Column("deadline_at", TIMESTAMP, nullable=True),
        sa.Column("host_seq", sa.Integer(), server_default="0", nullable=False),
        sa.Column("relay_seq", sa.Integer(), server_default="0", nullable=False),
        sa.Column("started_at", TIMESTAMP, nullable=True),
        sa.Column("finished_at", TIMESTAMP, nullable=True),
        sa.Column("progress", postgresql.JSONB(), nullable=True),
        sa.Column("output", postgresql.JSONB(), nullable=True),
        sa.Column("error", sa.String(length=32), nullable=True),
    ):
        op.add_column("runs", column, schema="run")
    op.execute(
        "UPDATE run.runs r SET renter_user_id = t.renter_user_id"
        " FROM rental.rentals t WHERE t.id = r.rental_id"
    )
    op.alter_column("runs", "renter_user_id", nullable=False, schema="run")
    op.create_foreign_key(
        op.f("fk_runs_renter_user_id_users"),
        "runs",
        "users",
        ["renter_user_id"],
        ["id"],
        source_schema="run",
        referent_schema="identity",
    )
    op.create_foreign_key(
        op.f("fk_runs_host_id_hosts"),
        "runs",
        "hosts",
        ["host_id"],
        ["id"],
        source_schema="run",
        referent_schema="host",
    )
    op.create_check_constraint(
        op.f("ck_runs_payment_status_valid"),
        "runs",
        "payment_status IN ('pending', 'held', 'captured', 'released', 'declined')",
        schema="run",
    )
    op.drop_constraint(
        op.f("uq_runs_rental_id_idempotency_key"), "runs", schema="run", type_="unique"
    )
    # Trước đây khoá chỉ duy nhất trong một rental. Run cũ bị trùng khoá theo người thuê
    # thì đổi khoá thành id của chính nó; bản cũ chưa có API nào trả lại run theo khoá.
    op.execute(
        "UPDATE run.runs r SET idempotency_key = r.id::text WHERE EXISTS ("
        " SELECT 1 FROM run.runs o WHERE o.renter_user_id = r.renter_user_id"
        " AND o.idempotency_key = r.idempotency_key AND o.id < r.id)"
    )
    op.create_unique_constraint(
        op.f("uq_runs_renter_user_id_idempotency_key"),
        "runs",
        ["renter_user_id", "idempotency_key"],
        schema="run",
    )
    op.create_index(
        "ix_runs_active_host",
        "runs",
        ["host_id"],
        schema="run",
        postgresql_where=sa.text(ACTIVE),
    )
    op.create_table(
        "run_events",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["run.runs.id"], name=op.f("fk_run_events_run_id_runs")
        ),
        sa.PrimaryKeyConstraint("run_id", "seq", name=op.f("pk_run_events")),
        schema="run",
    )
    op.create_table(
        "host_events",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("frame_hash", sa.String(length=64), nullable=False),
        sa.Column("ack", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["run.runs.id"], name=op.f("fk_host_events_run_id_runs")
        ),
        sa.PrimaryKeyConstraint("run_id", "event_id", name=op.f("pk_host_events")),
        schema="run",
    )

    op.execute(GUARD_RENTAL)
    op.execute(
        "CREATE TRIGGER rentals_terms_immutable BEFORE UPDATE ON rental.rentals"
        " FOR EACH ROW EXECUTE FUNCTION rental.guard_rental()"
    )
    op.execute(GUARD_RUN)
    op.execute(
        "CREATE TRIGGER runs_guard BEFORE UPDATE ON run.runs"
        " FOR EACH ROW EXECUTE FUNCTION run.guard_run()"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TRIGGER runs_guard ON run.runs")
    op.execute("DROP FUNCTION run.guard_run()")
    op.execute("DROP TRIGGER rentals_terms_immutable ON rental.rentals")
    op.execute("DROP FUNCTION rental.guard_rental()")
    op.drop_table("host_events", schema="run")
    op.drop_table("run_events", schema="run")
    op.drop_index("ix_runs_active_host", table_name="runs", schema="run")
    op.drop_constraint(
        op.f("uq_runs_renter_user_id_idempotency_key"),
        "runs",
        schema="run",
        type_="unique",
    )
    op.create_unique_constraint(
        op.f("uq_runs_rental_id_idempotency_key"),
        "runs",
        ["rental_id", "idempotency_key"],
        schema="run",
    )
    for column in (
        "error",
        "output",
        "progress",
        "finished_at",
        "started_at",
        "relay_seq",
        "host_seq",
        "deadline_at",
        "offer_expires_at",
        "lease_id",
        "host_session_id",
        "host_id",
        "agent_version_digest",
        "response",
        "request_hash",
        "payment_status",
        "renter_user_id",
    ):
        op.drop_column("runs", column, schema="run")
    op.drop_column("agent_versions", "submission_no", schema="registry")
    op.drop_column("rentals", "cancel_charge_percent", schema="rental")
    op.drop_table("pairing_codes", schema="host")
    op.drop_table("hosts", schema="host")
    op.execute("DROP SCHEMA IF EXISTS host")
