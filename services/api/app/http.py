"""Bao lỗi {code, message} dùng chung cho các route của Host và Run."""

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from .modules.review.store import ReviewError


class ContractRoute(APIRoute):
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
                    {"code": "invalid_request", "message": "Invalid request"},
                    status_code=422,
                )

        return route
