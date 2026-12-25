"""Loopback-only single-rental simulation. It never launches an agent or moves money."""

import json
import secrets
import socket
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import uvicorn
from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from services.api.app.modules.ledger import (
    Ledger,
    MemoryRepository,
    RentalSnapshot,
    on_run_state,
)
from services.api.app.modules.ledger.routes import get_ledger
from services.api.app.modules.ledger.routes import router as ledger_router
from services.api.app.modules.review.routes import Principal, current_principal

from .scenario1 import API, FRAME, Settings


def example(path):
    return API["paths"]["/v1/" + path]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["example"]


def application(settings):
    app = FastAPI()
    rental = example("rentals/{id}")
    listing = example("agents")[0].copy()
    listing["online"] = False
    device = None
    run = {}
    requests = {}
    renter = Principal(uuid4(), "end_user")
    terms = RentalSnapshot.from_rental(
        rental, renter_user_id=renter.user_id, developer_user_id=uuid4()
    )
    app.state.ledger = Ledger(MemoryRepository())
    # authenticate() below verifies the only renter token in this loopback fixture.
    app.dependency_overrides[current_principal] = lambda: renter
    app.dependency_overrides[get_ledger] = lambda: app.state.ledger
    app.include_router(ledger_router)

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return JSONResponse(
            {"code": exc.detail, "message": "Request rejected"},
            status_code=exc.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        return JSONResponse(
            {"code": "invalid_request", "message": "Invalid request"}, status_code=422
        )

    @app.middleware("http")
    async def authenticate(request, call_next):
        if request.method == "GET" and request.url.path == "/v1/agents":
            return await call_next(request)
        if request.headers.get("authorization") != "Bearer " + settings.renter_token:
            return JSONResponse(
                {"code": "unauthorized", "message": "Session required"}, status_code=401
            )
        return await call_next(request)

    @app.get("/v1/agents")
    async def catalog():
        return [listing]

    @app.get("/v1/rentals/{id}")
    async def snapshot(id: str):
        if id != settings.rental_id:
            raise HTTPException(404, "not_found")
        return rental

    @app.websocket("/v1/hosts/session")
    async def session(ws: WebSocket):
        nonlocal device
        if ws.headers.get("authorization") != "Bearer " + settings.device_token:
            return await ws.close()
        await ws.accept()
        hello = await ws.receive_json()
        FRAME.validate(hello)
        if (
            hello["type"] != "host.hello"
            or hello["host_id"] != settings.host_id
            or rental["digest"] not in hello["agent_version_digests"]
        ):
            return await ws.close(code=1008)
        listing["online"] = True
        device = ws
        try:
            while True:
                frame = await ws.receive_json()
                FRAME.validate(frame)
                if frame["type"] == "run.accept":
                    run["state"] = "accepted"  # prevents false pass if test ever ACKs
        except WebSocketDisconnect:
            listing["online"] = False
            device = None
            if run.get("state") == "offered":
                on_run_state(app.state.ledger, UUID(run["run_id"]), "unavailable")
                run.update(
                    state="unavailable", payment_status="released", error="host_offline"
                )

    @app.post("/v1/runs", status_code=202)
    async def create(body: dict, idempotency_key: UUID = Header()):
        if idempotency_key in requests:
            original, response = requests[idempotency_key]
            if original != body:
                raise HTTPException(409, "idempotency_conflict")
            return response
        if body.get("rental_id") != settings.rental_id or not isinstance(
            body.get("input"), dict
        ):
            raise HTTPException(422, "invalid_request")
        if run or not device:
            raise HTTPException(409, "conflict")
        run_id = uuid4()
        on_run_state(app.state.ledger, run_id, "created", terms)
        run.update(
            run_id=str(run_id),
            rental_id=settings.rental_id,
            state="offered",
            payment_status="held",
            started_at=None,
        )
        requests[idempotency_key] = (body, run.copy())
        now = datetime.now(timezone.utc)
        offer = dict(
            v=1,
            type="run.offer",
            event_id=str(uuid4()),
            run_id=run["run_id"],
            seq=1,
            sent_at=now.isoformat(),
            lease_id=str(uuid4()),
            rental_id=settings.rental_id,
            idempotency_key=str(uuid4()),
            offer_expires_at=(now + timedelta(seconds=10)).isoformat(),
            deadline_at=(now + timedelta(seconds=60)).isoformat(),
            agent_version_digest=rental["digest"],
            input=body["input"],
            connector_capabilities=[],
        )
        FRAME.validate(offer)
        await device.send_text(json.dumps(offer))
        return requests[idempotency_key][1]

    @app.get("/v1/runs/{id}")
    async def status(id: str):
        if id != run.get("run_id"):
            raise HTTPException(404, "not_found")
        return run

    return app


@contextmanager
def fake_relay():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        settings = Settings(
            f"http://127.0.0.1:{sock.getsockname()[1]}",
            example("rentals/{id}")["rental_id"],
            str(uuid4()),
            secrets.token_urlsafe(),
            secrets.token_urlsafe(),
        )
        config = uvicorn.Config(
            application(settings), log_level="error", ws="websockets-sansio"
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            until = time.monotonic() + 5
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= until:
                    raise RuntimeError("Loopback relay failed to start")
                time.sleep(0.02)
            yield settings
        finally:
            server.should_exit = True
            thread.join(timeout=5)
