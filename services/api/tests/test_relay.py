"""Relay chạy thật: uvicorn, PostgreSQL, Redis và WebSocket, không giả lập gì ở server.

Mỗi lần chạy tạo một DB riêng rồi xoá, vì các test này commit thật và sổ cái chỉ ghi thêm.
"""

import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from websockets.exceptions import InvalidStatus

from app.db import database_url
from app.modules.host.models import Host, PairingCode
from app.modules.host.relay import Relay
from app.modules.host.session import Closed, HostSession
from app.modules.rental.models import Rental

from relay_world import API_DIR, INPUT, RUN, Server, World

OUTPUT = {
    "vendor": "Harbour Print",
    "invoice_number": None,
    "date": None,
    "currency": "HKD",
    "subtotal": 10,
    "tax": None,
    "total": 10,
    "line_items": [],
    "warnings": [],
}
RELEASED = (["hold", "release"], {})


@pytest.fixture(scope="module")
def relay_engine():
    url = database_url()
    name = f"{url.database}_relay_{uuid4().hex[:12]}"
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(url.set(database=name))
    try:
        config = Config(str(API_DIR / "alembic.ini"))
        config.attributes["engine"] = engine
        command.upgrade(config, "head")
        yield engine
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(scope="module")
def server(relay_engine):
    server = Server(relay_engine.url.database)
    server.start()
    yield server
    server.kill()


@pytest.fixture
def world(relay_engine, server):
    return World(relay_engine, server)


# --- Ghép máy -----------------------------------------------------------------


def test_pairing_code_works_once_and_only_hashes_are_stored(world, relay_engine):
    created = world.call("dev", "POST", "hosts/pairing-codes", {})
    assert created.status_code == 201
    code = created.json()["pairing_code"]
    body = {"pairing_code": code.lower().replace("-", " "), "name": "Laptop"}

    with ThreadPoolExecutor(4) as pool:
        results = list(
            pool.map(lambda _: world.call(None, "POST", "hosts/pair", body), range(4))
        )

    assert sorted(r.status_code for r in results) == [201, 409, 409, 409]
    token = next(r for r in results if r.status_code == 201).json()["device_token"]
    with Session(relay_engine) as db:
        stored = [*db.scalars(select(Host.device_token_hash))]
        stored += db.scalars(select(PairingCode.code_hash))
    assert token not in stored and code.replace("-", "") not in stored
    names = [h["name"] for h in world.call("dev", "GET", "hosts").json()]
    assert names == ["Test laptop", "Laptop"]


def test_pairing_rejects_wrong_expired_and_excess_codes(world, relay_engine):
    def pair(code):
        body = {"pairing_code": code, "name": "x"}
        return world.call(None, "POST", "hosts/pair", body).status_code

    assert pair("AAAAA-AAAAA") == 401
    codes = [world.call("dev", "POST", "hosts/pairing-codes", {}) for _ in range(6)]
    assert [c.status_code for c in codes] == [201] * 5 + [409]
    with Session(relay_engine) as db:
        db.execute(
            update(PairingCode)
            .where(PairingCode.used_at.is_(None))
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        db.commit()
    assert pair(codes[0].json()["pairing_code"]) == 401
    assert world.call("dev", "POST", "hosts/pairing-codes", {}).status_code == 201


def test_only_the_owning_developer_manages_hosts(world):
    for who, status in [(None, 401), ("alice", 403), ("admin", 403)]:
        assert world.call(who, "GET", "hosts").status_code == status
        made = world.call(who, "POST", "hosts/pairing-codes", {})
        assert made.status_code == status
    assert world.call("mallory", "GET", "hosts").json() == []
    stolen = world.call("mallory", "POST", f"hosts/{world.host_id}/revoke", {})
    assert stolen.status_code == 404


# --- Phiên WSS và presence ----------------------------------------------------


def test_session_needs_a_live_device_token(world):
    for token in ("wrong", world.tokens["dev"]):
        with pytest.raises(InvalidStatus) as rejected:
            world.device(token=token)
        assert rejected.value.response.status_code == 401
    revoked = world.call("dev", "POST", f"hosts/{world.host_id}/revoke", {})
    assert revoked.status_code == 200
    with pytest.raises(InvalidStatus) as rejected:
        world.device()
    assert rejected.value.response.status_code == 403


def test_presence_follows_the_connection(world):
    assert world.online() is False
    with world.device():
        assert world.call("dev", "GET", "hosts").json()[0]["online"] is True
    world.wait_online(False)
    assert world.call("dev", "GET", "hosts").json()[0]["online"] is False


def test_heartbeats_keep_the_session_and_silence_ends_it(world):
    with world.device() as device:
        for _ in range(5):
            time.sleep(1)
            device.send_session("host.heartbeat")
        assert world.online() is True
        assert device.closed_with() == 4408
    world.wait_online(False)


def test_hello_must_match_the_device(world):
    with world.device(host_id=str(uuid4()), wait=False) as device:
        assert device.closed_with() == 1008


def test_foreign_versions_are_not_served(world):
    host_id, token = world.pair("mallory")
    with world.device(token=token, host_id=host_id, wait=False) as device:
        assert device.recv()["code"] == "not_found"
        assert world.online() is False
        assert world.start()["state"] == "unavailable"


def test_new_session_replaces_the_old_one(world):
    with world.device() as old, world.device() as new:
        assert old.closed_with() == 4409
        time.sleep(0.3)
        assert world.online() is True
        run = world.start()
        assert new.offer()["run_id"] == run["run_id"]


def test_bad_frames_do_not_kill_the_session(world):
    with world.device() as device:
        for raw in ("not json", "[]", '{"v": 2}', "[" * 5000):
            device.ws.send(raw)
            assert device.recv()["code"] == "invalid_frame"
        run = world.start()
        device.offer()
        device.ok("run.accept")
        assert world.run(run["run_id"])["state"] == "accepted"


def test_buffered_frames_cannot_outlive_the_heartbeat_deadline():
    class BufferedSocket:
        async def receive(self):
            return {"type": "websocket.receive", "text": "not json"}

    async def receive(seconds):
        session = HostSession(BufferedSocket(), uuid4(), Relay())
        return await session._receive(asyncio.get_running_loop().time() + seconds)

    assert asyncio.run(receive(5)) == "not json"
    with pytest.raises(Closed) as closed:
        asyncio.run(receive(0))
    assert closed.value.code == 4408


def test_oversized_frame_closes_the_session(world):
    with world.device() as device:
        device.ws.send("x" * (256 * 1024 + 1))
        assert device.closed_with() == 1009


# --- Luồng run ----------------------------------------------------------------


def test_happy_path_pays_once_and_streams_ordered_events(world):
    key = uuid4()
    with world.device() as device:
        run = world.start(key)
        assert (run["state"], run["payment_status"]) == ("offered", "held")
        run_id = run["run_id"]
        offer = device.offer()
        assert offer["input"] == INPUT and offer["seq"] == 1
        assert offer["agent_version_digest"] == world.digest
        assert world.books(run_id) == (["hold"], {"payer": -500, "reserved": 500})
        device.ok("run.accept")
        device.ok("run.started")
        device.ok("run.progress", percent=40, message="Reading")
        assert world.run(run_id)["progress"] == {"percent": 40, "message": "Reading"}
        device.ok("run.result", output=OUTPUT)

    done = world.run(run_id)
    assert (done["state"], done["payment_status"]) == ("succeeded", "captured")
    assert done["output"] == OUTPUT
    kinds, net = world.books(run_id)
    assert kinds == ["hold", "capture"]
    assert net == {"payer": -500, "developer": 425, "platform": 75}
    assert world.start(key) == run  # Gửi lặp nhận đúng response ban đầu.

    events = world.events(run_id)
    assert [i for i, _ in events] == [1, 2, 3, 4, 5, 6]
    assert [view["state"] for _, view in events] == [
        "created",
        "offered",
        "accepted",
        "running",
        "running",
        "succeeded",
    ]
    for _, view in events:
        RUN.validate(view)
    assert world.events(run_id, after=4) == events[4:]
    assert world.events(run_id, after=6) == []


def test_offline_before_ack_never_runs_or_charges(world):
    with world.device() as device:
        run_id = world.start()["run_id"]
        device.offer()
    run = world.wait(run_id, "unavailable")
    assert (run["error"], run["started_at"]) == ("host_offline", None)
    assert world.books(run_id) == RELEASED


def test_no_host_and_busy_host_are_unavailable(world):
    run = world.start()
    assert (run["state"], run["error"]) == ("unavailable", "host_offline")
    assert world.books(run["run_id"]) == RELEASED
    with world.device() as device:
        first = world.start()
        device.offer()
        second = world.start()
        assert (second["state"], second["error"]) == ("unavailable", "offer_rejected")
        device.ok("run.accept")
        assert world.run(first["run_id"])["state"] == "accepted"


def test_silent_host_lets_the_offer_expire(world):
    with world.device() as device:
        run_id = world.start()["run_id"]
        device.offer()
        time.sleep(1)
        device.send_session("host.heartbeat")  # Máy còn sống, chỉ không trả lời offer.
        run = world.wait(run_id, "unavailable")
        assert run["error"] == "offer_expired"
        device.refused("run.accept", "lease_expired")
    assert world.books(run_id) == RELEASED


def test_reject_and_host_failure_release_the_hold(world):
    with world.device() as device:
        first = world.start()["run_id"]
        device.offer()
        device.ok("run.reject", code="offer_rejected")
        assert world.run(first)["state"] == "unavailable"
        second = world.start()["run_id"]
        device.offer()
        device.ok("run.accept")
        device.ok("run.started")
        device.ok("run.failed", code="payment_failed")
        run = world.run(second)
        assert (run["state"], run["error"]) == ("failed", "adapter_failed")
    for run_id in (first, second):
        assert world.books(run_id) == RELEASED


def test_output_must_match_the_published_schema(world):
    with world.device() as device:
        run_id = world.start()["run_id"]
        device.offer()
        device.ok("run.accept")
        device.refused("run.result", "conflict", output=OUTPUT)  # chưa started
        device.ok("run.started")
        device.ok("run.result", output={"vendor": "only"})
        run = world.run(run_id)
        assert (run["state"], run["error"]) == ("failed", "invalid_output")
    assert world.books(run_id) == RELEASED


def test_unstorable_text_and_numbers_do_not_kill_the_session(world):
    """Postgres JSONB từ chối NUL, surrogate lẻ và vô cực; chỉ run đó được hỏng."""

    def running():
        device.send_session("host.heartbeat")
        run_id = world.start()["run_id"]
        device.offer()
        device.ok("run.accept")
        device.ok("run.started")
        return run_id

    def send_raw(frame, raw):
        device.ws.send(json.dumps(frame).replace('"@"', raw))
        return device.recv()

    with world.device() as device:
        for field, raw in [
            ("vendor", r'"\u0000"'),
            ("vendor", r'"\ud800"'),
            ("total", "1e400"),
        ]:
            run_id = running()
            if field == "vendor":
                progress = device.build("run.progress", percent=1, message="@")
                assert send_raw(progress, raw)["code"] == "invalid_frame"
            result = device.build("run.result", output={**OUTPUT, field: "@"})
            assert send_raw(result, raw)["type"] == "run.ack"
            run = world.run(run_id)
            assert (run["state"], run["error"]) == ("failed", "invalid_output")
            assert world.books(run_id) == RELEASED

        # Chuỗi văn bản "\u0000" (có dấu gạch chéo) là chữ bình thường, vẫn hợp lệ.
        run_id = running()
        device.ok("run.result", output={**OUTPUT, "vendor": r"C:\u0000"})
        assert world.run(run_id)["output"]["vendor"] == r"C:\u0000"

    for bad in ("\x00", "\ud800"):
        body = {"rental_id": world.rental_id, "input": {"text": bad}}
        assert world.call("alice", "POST", "runs", body).status_code == 422


def test_cancel_after_the_deadline_is_a_free_timeout(world, relay_engine):
    with world.device() as device:
        run_id = world.start()["run_id"]
        device.offer()
        device.ok("run.accept")
        with relay_engine.begin() as db:
            db.execute(
                text("UPDATE run.runs SET deadline_at = now() WHERE id = :id"),
                {"id": run_id},
            )
        late = world.call("alice", "POST", f"runs/{run_id}/cancel", {})
        assert late.status_code == 409
        assert world.run(run_id)["state"] == "timed_out"
    assert world.books(run_id) == RELEASED


def test_deadline_times_out_and_fences_the_late_result(relay_engine, server):
    world = World(relay_engine, server, timeout_seconds=1)
    with world.device() as device:
        run_id = world.start()["run_id"]
        device.offer()
        device.ok("run.accept")
        device.ok("run.started")
        for _ in range(3):
            time.sleep(1)
            device.send_session("host.heartbeat")
        world.wait(run_id, "timed_out")
        device.refused("run.result", "timed_out", output=OUTPUT)
    assert world.books(run_id) == RELEASED


def test_losing_the_host_mid_run_interrupts_and_frees_it(world):
    with world.device() as device:
        run_id = world.start()["run_id"]
        device.offer()
        device.ok("run.accept")
        device.ok("run.started")
    world.wait(run_id, "interrupted")
    assert world.books(run_id) == RELEASED
    with world.device() as again:
        again.lease, again.run_seq = device.lease, device.run_seq
        again.refused("run.result", "lease_expired", output=OUTPUT)


def test_revoking_closes_the_session_and_ends_the_run(world):
    with world.device() as device:
        run_id = world.start()["run_id"]
        device.offer()
        device.ok("run.accept")
        path = f"hosts/{world.host_id}/revoke"
        assert world.call("dev", "POST", path, {}).json()["online"] is False
        assert device.closed_with() == 4403
        world.wait(run_id, "interrupted")
        assert world.call("dev", "POST", path, {}).status_code == 200
    assert world.call("dev", "GET", "hosts").json() == []


def test_result_after_revocation_is_never_paid(world, relay_engine):
    """Thu hồi đã commit nhưng phiên chưa kịp đóng: kết quả tới lúc này phải bị chặn."""
    with world.device() as device:
        run_id = world.start()["run_id"]
        device.offer()
        device.ok("run.accept")
        device.ok("run.started")
        with relay_engine.begin() as db:
            db.execute(
                text("UPDATE host.hosts SET revoked_at = now() WHERE id = :id"),
                {"id": world.host_id},
            )
        device.refused("run.result", "device_revoked", output=OUTPUT)
    world.wait(run_id, "interrupted")
    assert world.books(run_id) == RELEASED


def test_replayed_and_forged_frames(world):
    with world.device() as device:
        run_id = world.start()["run_id"]
        device.offer()
        accept, ack = device.ok("run.accept")
        assert device.exchange(accept) == ack  # Gửi lặp nhận lại đúng ACK cũ.
        changed = {**accept, "type": "run.started"}
        assert device.exchange(changed)["code"] == "invalid_sequence"
        stale = {**device.build("run.started"), "seq": 1}
        assert device.exchange(stale)["code"] == "invalid_sequence"
        forged = {**device.build("run.started"), "lease_id": str(uuid4())}
        assert device.exchange(forged)["code"] == "lease_expired"
        assert device.exchange(device.build("run.cancel"))["code"] == "invalid_frame"
        assert world.run(run_id)["state"] == "accepted"

        host_id, token = world.pair("mallory")
        with world.device(
            token=token, host_id=host_id, digests=[], wait=False
        ) as foreign:
            foreign.lease, foreign.run_seq = device.lease, 50
            foreign.refused("run.started", "not_found")
        assert world.run(run_id)["state"] == "accepted"


def test_lost_result_ack_can_be_fetched_after_reconnect(world):
    with world.device() as device:
        run_id = world.start()["run_id"]
        device.offer()
        device.ok("run.accept")
        device.ok("run.started")
        result, ack = device.ok("run.result", output=OUTPUT)
    with world.device() as again:
        assert again.exchange(result) == ack
    assert world.books(run_id)[0] == ["hold", "capture"]


# --- Huỷ, idempotency, quyền đọc ----------------------------------------------


def test_cancel_is_free_before_and_after_accept(world):
    with world.device() as device:
        first = world.start()["run_id"]
        device.offer()
        cancelled = world.call("alice", "POST", f"runs/{first}/cancel", {})
        assert cancelled.status_code == 202
        assert cancelled.json()["payment_status"] == "released"
        assert device.recv()["type"] == "run.cancel"
        device.refused("run.accept", "cancelled")
        assert world.books(first) == RELEASED

        second = cancel_running(world, device, "released")
    assert world.books(second) == RELEASED
    assert world.call("dev", "GET", "earnings").json() == []


def cancel_running(world, device, payment):
    run_id = world.start()["run_id"]
    device.offer()
    device.ok("run.accept")
    device.ok("run.started")
    for _ in range(2):  # Huỷ lại không đổi kết quả.
        view = world.call("alice", "POST", f"runs/{run_id}/cancel", {}).json()
        RUN.validate(view)
        assert (view["state"], view["payment_status"]) == ("cancelled", payment)
    assert device.recv()["type"] == "run.cancel"
    device.refused("run.result", "cancelled", output=OUTPUT)
    device.ok("run.cancelled")
    return run_id


def test_configured_cancel_charge_is_pinned_when_renting(relay_engine, server):
    server.kill()
    server.extra = {"CANCEL_CHARGE_PERCENT": "50"}
    try:
        server.start()
        world = World(relay_engine, server)
        listed = world.call("alice", "GET", "agents").json()
        assert "costs 50% of the price" in listed[0]["refund_policy"]
    finally:
        server.kill()
        server.extra = {}
        server.start()
    with world.device() as device:  # Server đã về 0%, rental cũ giữ 50%.
        run_id = cancel_running(world, device, "captured")
    kinds, net = world.books(run_id)
    assert kinds == ["hold", "capture"]
    assert net == {"payer": -250, "developer": 212, "platform": 38}


def test_cancel_racing_the_result_settles_once(world):
    with world.device() as device:
        for _ in range(5):
            run_id = world.start()["run_id"]
            device.offer()
            device.ok("run.accept")
            device.ok("run.started")
            result = device.build("run.result", output=OUTPUT)
            with ThreadPoolExecutor(1) as pool:
                cancel = pool.submit(
                    world.call, "alice", "POST", f"runs/{run_id}/cancel", {}
                )
                device.ws.send(json.dumps(result))
                status = cancel.result().status_code
            run = world.run(run_id)
            if status == 202:
                assert run["state"] == "cancelled" and "output" not in run
                replies = {device.recv()["type"], device.recv()["type"]}
                assert replies == {"run.cancel", "error"}
            else:
                assert (status, run["state"]) == (409, "succeeded")
                assert device.recv()["type"] == "run.ack"
            kinds, net = world.books(run_id)
            settled = "release" if status == 202 else "capture"
            assert kinds == ["hold", settled] and "reserved" not in net
            device.send_session("host.heartbeat")


def test_parallel_retries_create_one_run(world):
    key = uuid4()
    with world.device() as device:
        with ThreadPoolExecutor(6) as pool:
            runs = list(pool.map(lambda _: world.start(key), range(6)))
        assert len({run["run_id"] for run in runs}) == 1
        device.offer()
        with pytest.raises(TimeoutError):
            device.recv(timeout=0.5)  # Chỉ một offer.
    other = {"rental_id": world.rental_id, "input": {"text": "other"}}
    conflict = world.call("alice", "POST", "runs", other, key)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "idempotency_conflict"


def test_bad_requests_never_create_a_run(world):
    def create(body, who="alice"):
        response = world.call(who, "POST", "runs", body)
        return response.status_code, response.json()["code"]

    good = {"rental_id": world.rental_id, "input": INPUT}
    assert create({**good, "input": {"nope": 1}}) == (422, "invalid_request")
    huge = {**good, "input": {"text": "x" * 250_000}}
    assert create(huge) == (413, "payload_too_large")
    assert create(good, "bob") == (404, "not_found")
    assert create(good, "dev") == (403, "forbidden")
    assert create(good, None) == (401, "unauthorized")


def test_runs_are_private_to_their_renter(world):
    run_id = world.start()["run_id"]
    for who, status in [("bob", 404), ("dev", 403), ("admin", 403), (None, 401)]:
        assert world.call(who, "GET", f"runs/{run_id}").status_code == status
        assert world.call(who, "GET", f"runs/{run_id}/events").status_code == status
        cancel = world.call(who, "POST", f"runs/{run_id}/cancel", {})
        assert cancel.status_code == status


# --- Độ bền -------------------------------------------------------------------


def test_rental_terms_and_final_states_are_locked_in_the_database(world, relay_engine):
    run_id = UUID(world.start()["run_id"])
    for statement in (
        update(Rental)
        .where(Rental.id == UUID(world.rental_id))
        .values(price_amount_minor=900),
        text("UPDATE run.runs SET status = 'succeeded' WHERE id = :id").bindparams(
            id=run_id
        ),
    ):
        with Session(relay_engine) as db, pytest.raises(IntegrityError):
            db.execute(statement)


def test_killed_api_recovers_open_runs_on_restart(relay_engine):
    server = Server(relay_engine.url.database)
    server.start()
    try:
        world = World(relay_engine, server)
        with world.device() as device:
            run_id = world.start()["run_id"]
            device.offer()
            device.ok("run.accept")
            device.ok("run.started")
            server.kill()
        server.start()
        run = world.run(run_id)
        assert (run["state"], run["payment_status"]) == ("interrupted", "released")
        assert world.books(run_id) == RELEASED
    finally:
        server.kill()
