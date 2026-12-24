"""POST /v1/rentals và GET /v1/rentals/{id}: thuê version đã duyệt với điều khoản chốt."""

import hashlib
import json
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ... import settings
from ...db import get_db
from ..ledger import configured_fee_bps
from ..registry.versions import approved_version
from ..review.routes import Principal, current_principal
from ..review.store import ReviewError
from .models import Rental


class RentalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: UUID
    plan_id: str = Field(max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    accept_disclosure: Literal[True]

    @field_validator("accept_disclosure", mode="before")
    @classmethod
    def _explicit_consent(cls, value: Any) -> Any:
        # Literal[True] nhận cả 1 và 1.0; đồng ý thì phải đúng là true.
        if value is not True:
            raise ValueError("accept_disclosure must be true")
        return value


class Price(BaseModel):
    id: str
    mode: Literal["per_successful_run"]
    currency: str
    amountMinor: int


class RentalView(BaseModel):
    rental_id: UUID
    status: Literal["active", "expired", "revoked"]
    version_id: UUID
    digest: str
    price: Price
    fee_bps: int
    cancel_charge_percent: int
    disclosures: dict[str, Any]
    scopes: list[str]
    payment_status: Literal["simulated", "authorized", "declined"]


class RentalRoute(APIRoute):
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
                    {"code": "invalid_request", "message": "Invalid rental request"},
                    status_code=422,
                )

        return route


def _request_hash(body: RentalRequest) -> str:
    # Chuẩn hoá trước khi hash: đổi thứ tự khoá hay khoảng trắng không tính là khác.
    canonical = json.dumps(
        body.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _view(rental: Rental) -> RentalView:
    return RentalView(
        rental_id=rental.id,
        status=rental.status,
        version_id=rental.agent_version_id,
        digest=rental.agent_version_digest,
        price=Price(
            id=rental.plan_id,
            mode=rental.price_mode,
            currency=rental.currency,
            amountMinor=rental.price_amount_minor,
        ),
        fee_bps=rental.fee_bps,
        cancel_charge_percent=rental.cancel_charge_percent,
        disclosures=rental.disclosures,
        scopes=rental.scopes,
        payment_status=rental.payment_status,
    )


def _find_by_key(db: Session, renter_user_id: UUID, key: UUID) -> Rental | None:
    return db.scalar(
        select(Rental).where(
            Rental.renter_user_id == renter_user_id, Rental.idempotency_key == key
        )
    )


def _replay(rental: Rental, request_hash: str) -> RentalView:
    if rental.request_hash != request_hash:
        raise ReviewError(
            409, "idempotency_conflict", "Idempotency-Key reused with another request"
        )
    # Gửi lại nhận đúng kết quả lúc tạo, kể cả khi rental đã hết hạn hay bị thu hồi.
    return _view(rental).model_copy(update={"status": "active"})


router = APIRouter(prefix="/v1/rentals", route_class=RentalRoute)
Db = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.post("", operation_id="createRental", status_code=201)
def create_rental(
    body: RentalRequest,
    actor: Actor,
    db: Db,
    key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> RentalView:
    if actor.role != "end_user":
        raise ReviewError(403, "forbidden", "End user access required")
    request_hash = _request_hash(body)
    existing = _find_by_key(db, actor.user_id, key)
    if existing is not None:
        return _replay(existing, request_hash)

    version = approved_version(db, body.version_id)
    if version is None:
        # Version chờ duyệt hay bị từ chối trả lời y như version không tồn tại.
        raise ReviewError(404, "not_found", "No approved version")
    plan = next((p for p in version.pricing_plans if p["id"] == body.plan_id), None)
    if plan is None:
        raise ReviewError(422, "invalid_request", "Unknown pricing plan")

    rental = Rental(
        renter_user_id=actor.user_id,
        agent_version_id=version.version_id,
        agent_version_digest=version.digest,
        plan_id=plan["id"],
        price_mode=plan["mode"],
        price_amount_minor=plan["amountMinor"],
        currency=plan["currency"],
        fee_bps=configured_fee_bps(),
        cancel_charge_percent=settings.CANCEL_CHARGE_PERCENT,
        disclosures=version.disclosures,
        scopes=version.scopes,
        status="active",
        payment_status="simulated",
        idempotency_key=key,
        request_hash=request_hash,
    )
    db.add(rental)
    try:
        db.commit()
    except IntegrityError:
        # Hai request cùng key chạy song song: request thua đọc lại rental đã thắng.
        db.rollback()
        existing = _find_by_key(db, actor.user_id, key)
        if existing is None:
            raise
        return _replay(existing, request_hash)
    return _view(rental)


@router.get("/{id}", operation_id="getRental")
def get_rental(id: UUID, actor: Actor, db: Db) -> RentalView:
    rental = db.get(Rental, id)
    # Rental của người khác trả lời y như không tồn tại.
    if rental is None or rental.renter_user_id != actor.user_id:
        raise ReviewError(404, "not_found", "Rental not found")
    return _view(rental)
