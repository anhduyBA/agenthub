from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from scripts.e2e.scenario1 import API, ENTRY, SPEC, validator
from services.api.app.main import app
from services.api.app.modules.ledger import Ledger, MemoryRepository, RentalSnapshot
from services.api.app.modules.ledger.routes import get_ledger
from services.api.app.modules.review.routes import Principal, current_principal

EARNINGS = validator(SPEC.as_uri() + "#/components/schemas/Earnings")


def example(path):
    return API["paths"][path]["get"]["responses"]["200"]["content"]["application/json"][
        "example"
    ]


@pytest.fixture
def setup():
    ledger = Ledger(MemoryRepository())
    row = example("/v1/ledger")[0]
    run_id = UUID(row["run_id"])
    snapshot = RentalSnapshot(
        UUID(row["rental_id"]), uuid4(), uuid4(), "USD", 500, 1500
    )
    ledger.hold(run_id, snapshot)
    ledger.capture(run_id)
    app.dependency_overrides[get_ledger] = lambda: ledger
    try:
        with TestClient(app) as client:
            yield client, snapshot, f"/v1/ledger?run_id={run_id}"
    finally:
        app.dependency_overrides.pop(get_ledger, None)


def login(monkeypatch, user_id, role):
    monkeypatch.setitem(
        app.dependency_overrides, current_principal, lambda: Principal(user_id, role)
    )


def test_owner_and_audited_admin(setup, monkeypatch, caplog):
    client, terms, url = setup
    login(monkeypatch, terms.renter_user_id, "end_user")
    response = client.get(url)
    assert response.status_code == 200
    assert response.json() == example("/v1/ledger")
    for entry in response.json():
        ENTRY.validate(entry)
    admin = uuid4()
    login(monkeypatch, admin, "admin")
    assert client.get(url).json() == response.json()
    assert str(admin) in caplog.text
    assert response.json()[0]["run_id"] in caplog.text


def test_auth_and_hidden_journals(setup, monkeypatch):
    client, terms, url = setup
    for target in (url, "/v1/earnings"):
        response = client.get(target, headers={"X-Role": "admin"})
        assert response.status_code == 401
        assert response.json()["code"] == "unauthorized"
    for user, role in [(uuid4(), "end_user"), (terms.developer_user_id, "developer")]:
        login(monkeypatch, user, role)
        foreign = client.get(url)
        missing = client.get(f"/v1/ledger?run_id={uuid4()}")
        assert foreign.status_code == missing.status_code == 404
        assert foreign.json() == missing.json()
        assert foreign.json()["code"] == "not_found"
    for target in ("/v1/ledger", "/v1/ledger?run_id=bad"):
        response = client.get(target)
        assert response.status_code == 422
        assert response.json()["code"] == "invalid_request"


def test_own_earnings_only(setup, monkeypatch):
    client, terms, _ = setup
    for role in ("admin", "end_user"):
        login(monkeypatch, uuid4(), role)
        response = client.get("/v1/earnings")
        assert response.status_code == 403
        assert response.json()["code"] == "forbidden"
    login(monkeypatch, uuid4(), "developer")
    assert (
        client.get(f"/v1/earnings?developer_user_id={terms.developer_user_id}").json()
        == []
    )
    login(monkeypatch, terms.developer_user_id, "developer")
    response = client.get("/v1/earnings")
    assert response.status_code == 200
    assert response.json() == example("/v1/earnings")
    EARNINGS.validate(response.json()[0])
