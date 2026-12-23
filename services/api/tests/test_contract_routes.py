"""Mọi route app phục vụ phải có trong hợp đồng OpenAPI của Duy (đúng path và method)."""

from app.main import app
from scripts.e2e.scenario1 import API

# Route vận hành, không thuộc hợp đồng v1.
OUTSIDE_CONTRACT = {("/health", "get")}


def test_served_routes_exist_in_the_contract():
    served = {
        (path, method)
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    }
    contract = {
        (path, method)
        for path, methods in API["paths"].items()
        for method in methods
        if method in {"get", "post", "put", "patch", "delete"}
    }

    assert served - OUTSIDE_CONTRACT <= contract, served - OUTSIDE_CONTRACT - contract
