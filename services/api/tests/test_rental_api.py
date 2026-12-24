"""API thuê agent: chỉ version đã duyệt, điều khoản chốt lúc thuê, idempotency, chỉ chủ xem."""

from copy import deepcopy
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update

from agenthub_review import load_manifest, validate_manifest
from app.db import get_db
from app.main import app
from app.modules.identity.models import User
from app.modules.identity.tokens import issue_token
from app.modules.billing.repository import SqlRepository
from app.modules.ledger import (
    Ledger,
    MemoryRepository,
    RentalSnapshot,
    on_run_state,
)
from app.modules.registry.models import Agent, AgentVersion
from app.modules.rental import routes as rental_routes
from app.modules.rental.access import rental_for_run
from app.modules.rental.models import Rental
from app.modules.review.store import ReviewError
from app.modules.run.models import Run
from scripts.e2e.scenario1 import SPEC, validator

RENTAL = validator(SPEC.as_uri() + "#/components/schemas/Rental")
ENTRY = validator(SPEC.as_uri() + "#/components/schemas/LedgerEntry")
EARNINGS = validator(SPEC.as_uri() + "#/components/schemas/Earnings")
EXAMPLE = Path(__file__).resolve().parents[3] / "docs/manifest.example.yaml"
URL = "/v1/rentals"


def variant(manifest: dict, version: str, connectors=()) -> tuple[dict, str]:
    changed = deepcopy(manifest)
    changed["metadata"]["version"] = version
    changed["spec"]["connectors"] = list(connectors)
    return changed, validate_manifest(changed)


@pytest.fixture
def users(session) -> dict[str, User]:
    users = {
        name: User(
            email=f"{name}@test.local",
            password_hash="unused",
            role=role,
            display_name=name.title(),
        )
        for name, role in [
            ("alice", "end_user"),
            ("bob", "end_user"),
            ("dev", "developer"),
            ("admin", "admin"),
        ]
    }
    session.add_all(users.values())
    session.flush()
    return users


@pytest.fixture
def versions(session, users) -> dict[str, AgentVersion]:
    """Một agent của dev: hai version đã duyệt, một chờ duyệt, một bị từ chối."""
    agent = Agent(
        developer_user_id=users["dev"].id,
        slug="invoice-reader",
        idempotency_key=uuid4(),
    )
    session.add(agent)
    session.flush()
    base, digest = load_manifest(EXAMPLE)
    drive = {
        "id": "google_drive_read",
        "protocol": "mcp",
        "authMode": "brokered_oauth",
        "scopes": ["drive.readonly"],
        "configSchema": {"type": "object", "properties": {}},
    }
    rows = {"approved": (base, digest, "approved")}
    for name, version, status, connectors in [
        ("drive", "0.2.0", "approved", [drive]),
        ("pending", "0.3.0", "pending", []),
        ("rejected", "0.4.0", "rejected", []),
    ]:
        rows[name] = (*variant(base, version, connectors), status)
    versions = {
        name: AgentVersion(
            agent_id=agent.id,
            version=manifest["metadata"]["version"],
            digest=digest,
            manifest=manifest,
            status=status,
            idempotency_key=uuid4(),
        )
        for name, (manifest, digest, status) in rows.items()
    }
    session.add_all(versions.values())
    session.flush()
    return versions


@pytest.fixture
def client(session):
    app.dependency_overrides[get_db] = lambda: session
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


def bearer(session, user) -> dict[str, str]:
    token = issue_token(session, user)
    session.flush()
    return {"Authorization": f"Bearer {token}"}


def rent(client, headers, version, key=None, **body):
    payload = {"version_id": str(version.id), "plan_id": "per_run_v1"}
    payload["accept_disclosure"] = True
    return client.post(
        URL,
        headers={**headers, "Idempotency-Key": key or str(uuid4())},
        json={**payload, **body},
    )


def rental_count(session) -> int:
    return session.scalar(select(func.count()).select_from(Rental))


def test_rent_approved_version_freezes_published_terms(
    client, session, users, versions
):
    version = versions["approved"]
    response = rent(client, bearer(session, users["alice"]), version)

    assert response.status_code == 201
    body = response.json()
    RENTAL.validate(body)
    spec = version.manifest["spec"]
    assert body["version_id"] == str(version.id)
    assert body["digest"] == version.digest
    assert body["price"] == spec["pricingPlans"][0]
    assert body["disclosures"] == spec["disclosures"]
    assert body["scopes"] == []
    assert body["fee_bps"] == 1500
    assert body["status"] == "active"
    assert body["payment_status"] == "simulated"
    row = session.get(Rental, body["rental_id"])
    assert row.renter_user_id == users["alice"].id


def test_rental_consents_to_connector_scopes(client, session, users, versions):
    response = rent(client, bearer(session, users["alice"]), versions["drive"])

    assert response.status_code == 201
    assert response.json()["scopes"] == ["drive.readonly"]


def test_terms_do_not_follow_later_fee_changes(
    client, session, users, versions, monkeypatch
):
    headers = bearer(session, users["alice"])
    version = versions["approved"]
    first = rent(client, headers, version).json()

    # Sàn đổi phí sau khi đã thuê: rental cũ giữ phí cũ, rental mới theo phí mới.
    # Giá thì không đổi được trên version cũ: version bất biến (test_registry_schema).
    monkeypatch.setenv("AGENTHUB_FEE_BPS", "2000")

    again = client.get(f"{URL}/{first['rental_id']}", headers=headers).json()
    newer = rent(client, headers, version).json()

    assert again == first
    assert (first["fee_bps"], newer["fee_bps"]) == (1500, 2000)


def test_same_key_and_body_returns_the_original_rental(
    client, session, users, versions
):
    headers = bearer(session, users["alice"])
    key = str(uuid4())
    first = rent(client, headers, versions["approved"], key=key)
    replay = client.post(
        URL,
        headers={**headers, "Idempotency-Key": key},
        # Cùng nội dung nhưng khác thứ tự khoá: vẫn là cùng một request.
        json={
            "accept_disclosure": True,
            "plan_id": "per_run_v1",
            "version_id": str(versions["approved"].id),
        },
    )

    assert first.status_code == replay.status_code == 201
    assert replay.json() == first.json()
    assert rental_count(session) == 1


def test_same_key_with_another_body_conflicts(client, session, users, versions):
    headers = bearer(session, users["alice"])
    key = str(uuid4())
    rent(client, headers, versions["approved"], key=key)
    response = rent(client, headers, versions["drive"], key=key)

    assert response.status_code == 409
    assert response.json()["code"] == "idempotency_conflict"
    assert rental_count(session) == 1


def test_key_is_scoped_to_the_renter(client, session, users, versions):
    key = str(uuid4())
    alice = rent(client, bearer(session, users["alice"]), versions["approved"], key)
    bob = rent(client, bearer(session, users["bob"]), versions["approved"], key)

    assert alice.status_code == bob.status_code == 201
    assert alice.json()["rental_id"] != bob.json()["rental_id"]


def test_racing_duplicate_returns_the_winner(
    client, session, users, versions, monkeypatch
):
    headers = bearer(session, users["alice"])
    key = str(uuid4())
    first = rent(client, headers, versions["approved"], key=key).json()

    # Giả lập request song song: lần kiểm tra đầu chưa thấy rental của request kia.
    lookup = rental_routes._find_by_key
    calls = []

    def racing_lookup(*args):
        calls.append(args)
        return None if len(calls) == 1 else lookup(*args)

    monkeypatch.setattr(rental_routes, "_find_by_key", racing_lookup)
    response = rent(client, headers, versions["approved"], key=key)

    assert len(calls) == 2  # Lần đầu bỏ sót, lần hai đọc lại sau khi INSERT bị chặn.
    assert response.status_code == 201
    assert response.json() == first
    assert rental_count(session) == 1


@pytest.mark.parametrize("name", ["dev", "admin"])
def test_only_end_users_can_rent(client, session, users, versions, name):
    response = rent(client, bearer(session, users[name]), versions["approved"])

    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


def test_renting_needs_a_session(client, versions):
    response = rent(client, {}, versions["approved"])

    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_unapproved_versions_look_missing(client, session, users, versions):
    headers = bearer(session, users["alice"])
    missing = client.post(
        URL,
        headers={**headers, "Idempotency-Key": str(uuid4())},
        json={
            "version_id": str(uuid4()),
            "plan_id": "per_run_v1",
            "accept_disclosure": True,
        },
    )
    for name in ("pending", "rejected"):
        response = rent(client, headers, versions[name])
        assert response.status_code == 404
        assert response.json() == missing.json()
    assert missing.json()["code"] == "not_found"
    assert rental_count(session) == 0


@pytest.mark.parametrize(
    "change",
    [
        {"plan_id": "per_run_v9"},
        {"plan_id": "Bad-Plan"},
        {"accept_disclosure": False},
        {"accept_disclosure": None},
        {"accept_disclosure": 1},
        {"accept_disclosure": "true"},
        {"version_id": "not-a-uuid"},
        {"refund": True},
    ],
    ids=[
        "unknown-plan",
        "bad-plan",
        "declined",
        "no-consent",
        "one",
        "text",
        "bad-id",
        "extra",
    ],
)
def test_invalid_rental_requests(client, session, users, versions, change):
    response = rent(
        client, bearer(session, users["alice"]), versions["approved"], **change
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    assert rental_count(session) == 0


def test_rental_needs_an_idempotency_key(client, session, users, versions):
    response = client.post(
        URL,
        headers=bearer(session, users["alice"]),
        json={
            "version_id": str(versions["approved"].id),
            "plan_id": "per_run_v1",
            "accept_disclosure": True,
        },
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"


def test_only_the_renter_reads_a_rental(client, session, users, versions):
    created = rent(client, bearer(session, users["alice"]), versions["approved"])
    url = f"{URL}/{created.json()['rental_id']}"

    own = client.get(url, headers=bearer(session, users["alice"]))
    missing = client.get(f"{URL}/{uuid4()}", headers=bearer(session, users["bob"]))
    assert own.status_code == 200
    assert own.json() == created.json()
    for name in ("bob", "dev", "admin"):
        foreign = client.get(url, headers=bearer(session, users[name]))
        assert foreign.status_code == 404
        assert foreign.json() == missing.json()
    assert client.get(url).status_code == 401


# --- Kiểm tra rental cho Run API (rental_for_run) ---


@pytest.fixture
def rented(client, session, users, versions) -> UUID:
    response = rent(client, bearer(session, users["alice"]), versions["approved"])
    return UUID(response.json()["rental_id"])


def test_renter_gets_terms_ready_for_the_ledger(session, users, versions, rented):
    runnable = rental_for_run(session, rented, users["alice"].id)

    version = versions["approved"]
    assert runnable.terms == RentalSnapshot(
        rental_id=rented,
        renter_user_id=users["alice"].id,
        developer_user_id=users["dev"].id,
        currency="USD",
        amount_minor=500,
        fee_bps=1500,
    )
    assert runnable.digest == version.digest
    assert runnable.input_schema == version.manifest["spec"]["inputSchema"]
    # Điều khoản đưa thẳng vào ledger của Duy được: giữ 500, capture chia 75 + 425.
    ledger = Ledger(MemoryRepository())
    run_id = uuid4()
    ledger.hold(run_id, runnable.terms)
    ledger.capture(run_id)
    [earnings] = ledger.earnings(users["dev"].id)
    assert (earnings.platform_fee_minor, earnings.developer_share_minor) == (75, 425)


def test_someone_elses_rental_looks_missing(session, users, rented):
    errors = []
    for rental_id, user in [(rented, users["bob"]), (uuid4(), users["alice"])]:
        with pytest.raises(ReviewError) as caught:
            rental_for_run(session, rental_id, user.id)
        errors.append((caught.value.status, caught.value.code, caught.value.message))

    assert errors[0] == errors[1] == (404, "not_found", "Rental not found")


@pytest.mark.parametrize("status", ["expired", "revoked"])
def test_inactive_rental_cannot_start_runs(session, users, rented, status):
    session.execute(update(Rental).where(Rental.id == rented).values(status=status))

    with pytest.raises(ReviewError) as caught:
        rental_for_run(session, rented, users["alice"].id)

    assert (caught.value.status, caught.value.code) == (409, "conflict")


def test_rental_on_unapproved_version_cannot_start_runs(session, users, versions):
    # API không bao giờ tạo rental như vậy; ghi thẳng vào DB để thử nhánh phòng thủ.
    pending = versions["pending"]
    rental = Rental(
        renter_user_id=users["alice"].id,
        agent_version_id=pending.id,
        agent_version_digest=pending.digest,
        plan_id="per_run_v1",
        price_mode="per_successful_run",
        price_amount_minor=500,
        currency="USD",
        fee_bps=1500,
        disclosures={},
        scopes=[],
        idempotency_key=uuid4(),
        request_hash="0" * 64,
    )
    session.add(rental)
    session.flush()

    with pytest.raises(ReviewError) as caught:
        rental_for_run(session, rental.id, users["alice"].id)

    assert (caught.value.status, caught.value.code) == (409, "conflict")


# --- Cả luồng trên Postgres: thuê -> run -> hold/capture -> API sổ cái ---


def test_ledger_api_reads_postgres(client, session, users, versions, rented):
    runnable = rental_for_run(session, rented, users["alice"].id)
    run = Run(
        rental_id=rented,
        renter_user_id=users["alice"].id,
        idempotency_key=str(uuid4()),
    )
    session.add(run)
    session.flush()
    ledger = Ledger(SqlRepository(session))
    on_run_state(ledger, run.id, "created", runnable.terms)
    on_run_state(ledger, run.id, "succeeded")
    url = f"/v1/ledger?run_id={run.id}"

    own = client.get(url, headers=bearer(session, users["alice"]))
    admin = client.get(url, headers=bearer(session, users["admin"]))
    foreign = client.get(url, headers=bearer(session, users["bob"]))
    missing = client.get(
        f"/v1/ledger?run_id={uuid4()}", headers=bearer(session, users["bob"])
    )
    earnings = client.get("/v1/earnings", headers=bearer(session, users["dev"]))

    assert own.status_code == admin.status_code == 200
    assert admin.json() == own.json()
    for entry in own.json():
        ENTRY.validate(entry)
    assert [e["kind"] for e in own.json()] == ["hold", "capture"]
    assert own.json()[1]["postings"] == [
        {"account": "reserved", "side": "debit", "amount_minor": 500},
        {"account": "developer", "side": "credit", "amount_minor": 425},
        {"account": "platform", "side": "credit", "amount_minor": 75},
    ]
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert earnings.status_code == 200
    EARNINGS.validate(earnings.json()[0])
    assert earnings.json()[0]["developer_share_minor"] == 425
    # Trigger cân bằng chạy lúc commit; test không commit nên ép chạy ngay.
    session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
