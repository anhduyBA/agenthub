"""Read-only v1 views. Identity supplies the same verified account as Review."""

import logging
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from ...db import get_db
from ..billing.repository import SqlRepository
from ..review.routes import Principal, current_principal
from ..review.store import ReviewError
from .domain import Earnings, Operation, Posting
from .service import Ledger

audit = logging.getLogger("agenthub.audit.ledger")


@dataclass(frozen=True)
class LedgerEntry:
    """Public projection excludes ownership, fee snapshot and internal reason."""

    run_id: UUID
    rental_id: UUID
    kind: Operation
    currency: str
    postings: tuple[Posting, ...]


class LedgerRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def route(request):
            try:
                return await handle(request)
            except ReviewError as exc:
                # Shared principal dependency currently raises ReviewError.
                return JSONResponse(
                    {"code": exc.code, "message": exc.message}, status_code=exc.status
                )
            except RequestValidationError:
                return JSONResponse(
                    {"code": "invalid_request", "message": "Invalid ledger request"},
                    status_code=422,
                )

        return route


def get_ledger(db: Annotated[Session, Depends(get_db)]) -> Ledger:
    """Postgres-backed. Tests swap in a memory ledger via dependency_overrides."""
    return Ledger(SqlRepository(db))


router = APIRouter(prefix="/v1", route_class=LedgerRoute)
Actor = Annotated[Principal, Depends(current_principal)]
Store = Annotated[Ledger, Depends(get_ledger)]


@router.get("/ledger", operation_id="ledger")
def ledger(run_id: UUID, actor: Actor, store: Store) -> list[LedgerEntry]:
    entries = store.journal(run_id)
    if actor.role == "admin":
        audit.warning("Admin ledger read user_id=%s run_id=%s", actor.user_id, run_id)
    elif entries and entries[0].rental.renter_user_id != actor.user_id:
        entries = ()
    if not entries:
        raise ReviewError(404, "not_found", "Journal not found")
    return [
        LedgerEntry(e.run_id, e.rental.rental_id, e.kind, e.rental.currency, e.postings)
        for e in entries
    ]


@router.get("/earnings", operation_id="earnings")
def earnings(actor: Actor, store: Store) -> list[Earnings]:
    if actor.role != "developer":
        raise ReviewError(403, "forbidden", "Developer access required")
    return store.earnings(actor.user_id)
