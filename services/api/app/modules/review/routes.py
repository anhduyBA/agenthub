from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ...db import get_db
from ..identity.tokens import find_account
from ..registry.store import SqlReviewStore
from .store import Decision, Review, ReviewError


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    role: Literal["end_user", "developer", "admin"]


bearer = HTTPBearer(auto_error=False)


def current_principal(
    db: Annotated[Session, Depends(get_db)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    """Fail closed: only a live Identity session yields an account."""
    account = find_account(db, credentials.credentials) if credentials else None
    if account is None:
        raise ReviewError(401, "unauthorized", "Account session required")
    return Principal(account.id, account.role)


def admin(actor: Annotated[Principal, Depends(current_principal)]) -> Principal:
    if actor.role != "admin":
        raise ReviewError(403, "forbidden", "Admin access required")
    return actor


def get_store(db: Annotated[Session, Depends(get_db)]) -> SqlReviewStore:
    """Listing in Postgres. Tests swap in MemoryStore via dependency_overrides."""
    return SqlReviewStore(db)


class ReviewRoute(APIRoute):
    """Keep shared error envelopes local to these routes until API-wide handlers land."""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def route(request):
            try:
                return await handle(request)
            except ReviewError as exc:
                return JSONResponse(
                    {"code": exc.code, "message": exc.message}, status_code=exc.status
                )
            except RequestValidationError:
                return JSONResponse(
                    {"code": "invalid_request", "message": "Invalid review request"},
                    status_code=422,
                )

        return route


router = APIRouter(prefix="/v1/admin/versions", route_class=ReviewRoute)
catalog_stub = APIRouter(prefix="/v1/agents", route_class=ReviewRoute)
Store = Annotated[SqlReviewStore, Depends(get_store)]
Admin = Annotated[Principal, Depends(admin)]


@router.get("")
def pending_versions(actor: Admin, store: Store):
    return store.pending()


@router.post("/{id}/review")
def review_version(
    id: UUID,
    body: Decision,
    actor: Admin,
    store: Store,
    key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> Review:
    return store.decide(actor.user_id, id, key, body)


@catalog_stub.get("")
def list_agents(store: Store):
    return list(store.catalog().values())


@catalog_stub.get("/{id}")
def get_agent(id: UUID, store: Store):
    listing = store.catalog().get(id)
    if listing is None:
        raise ReviewError(404, "not_found", "No approved listing")
    return listing
