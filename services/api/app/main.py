import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

from .db import get_engine
from .modules.catalog.routes import router as catalog_router
from .modules.host.relay import Relay
from .modules.host.routes import router as host_router
from .modules.host.session import router as host_session_router
from .modules.identity.routes import router as identity_router
from .modules.ledger.routes import router as ledger_router
from .modules.registry.routes import router as registry_router
from .modules.rental.routes import router as rental_router
from .modules.review.routes import router as review_router
from .modules.run import service as runs
from .modules.run.routes import router as run_router

SWEEP_SECONDS = 1
logger = logging.getLogger("agenthub")


def _with_db(action) -> None:
    with Session(get_engine()) as db:
        action(db)


async def _sweep() -> None:
    """Đóng offer và lease quá hạn, kể cả khi máy im lặng."""
    while True:
        await asyncio.sleep(SWEEP_SECONDS)
        try:
            await run_in_threadpool(_with_db, runs.expire_overdue)
        except Exception:
            logger.exception("Lease sweep failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # DB hỏng hoặc chưa migrate thì dừng ngay ở đây, không báo healthy.
    await run_in_threadpool(_with_db, runs.recover_after_restart)
    sweeper = asyncio.create_task(_sweep())
    yield
    sweeper.cancel()


if not logging.getLogger("agenthub").handlers:
    # uvicorn chỉ cấu hình logger của nó; log có run_id phải ra stdout của container.
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)

app = FastAPI(title="AgentHub API", lifespan=lifespan)
app.state.relay = Relay()


@app.exception_handler(DataError)
def unstorable(request, exc: DataError) -> JSONResponse:
    """Postgres không lưu được giá trị, ví dụ chuỗi có ký tự NUL: lỗi của người gửi."""
    logger.warning("Unstorable value path=%s", request.url.path)
    return JSONResponse(
        {"code": "invalid_request", "message": "Unsupported characters in request"}, 422
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


for router in (
    identity_router,
    rental_router,
    registry_router,
    review_router,
    catalog_router,
    ledger_router,
    host_router,
    host_session_router,
    run_router,
):
    app.include_router(router)
