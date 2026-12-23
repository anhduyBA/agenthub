"""Catalog công khai: GET /v1/agents và GET /v1/agents/{id}, không cần đăng nhập.

Chỉ hiện version được duyệt mới nhất của mỗi agent. Đọc qua store của review
(`get_store`): bản SQL khi chạy thật, MemoryStore trong test của Duy.
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from ..registry.store import SqlReviewStore
from ..review.routes import get_store
from ..review.store import ReviewError


class CatalogRoute(APIRoute):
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
                    {"code": "invalid_request", "message": "Invalid catalog request"},
                    status_code=422,
                )

        return route


router = APIRouter(prefix="/v1/agents", route_class=CatalogRoute)
Store = Annotated[SqlReviewStore, Depends(get_store)]


@router.get("", operation_id="listAgents")
def list_agents(store: Store) -> list[dict[str, Any]]:
    return list(store.catalog().values())


@router.get("/{id}", operation_id="getAgent")
def get_agent(id: UUID, store: Store) -> dict[str, Any]:
    # Vài agent ở vòng loại: đọc cả catalog rồi chọn, giữ nguyên giao diện store.
    listing = store.catalog().get(id)
    if listing is None:
        raise ReviewError(404, "not_found", "No approved listing")
    return listing
