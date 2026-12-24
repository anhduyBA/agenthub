"""Cửa công khai của Run cho module khác."""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from .models import Run


def rentals_of_runs(db: Session, run_ids: Iterable[UUID]) -> dict[UUID, UUID]:
    """Rental của từng run; run không tồn tại thì không có trong kết quả."""
    rows = db.execute(select(Run.id, Run.rental_id).where(Run.id.in_(set(run_ids))))
    return dict(rows.all())


def runs_of(rental_ids: Select) -> Select:
    """Subquery id các run thuộc những rental này."""
    return select(Run.id).where(Run.rental_id.in_(rental_ids))
