"""Cửa công khai của Run cho module khác."""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Run


def rentals_of_runs(db: Session, run_ids: Iterable[UUID]) -> dict[UUID, UUID]:
    """Rental của từng run; run không tồn tại thì không có trong kết quả."""
    rows = db.execute(select(Run.id, Run.rental_id).where(Run.id.in_(set(run_ids))))
    return dict(rows.all())
