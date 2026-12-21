import json
import sys
from pathlib import Path

import pytest

from mcp_host.main import create_app
from mcp_host.shared.errors import STATUS


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from advisor import contracts

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[3] / "contracts/fraud/http.v1.json").read_text("utf8")
)


@pytest.mark.parametrize("profile,contract", [("local", CONTRACT), ("test", contracts.http())])
def test_host_api_matches_web_contract(monkeypatch, profile, contract):
    monkeypatch.setenv("APP_PROFILE", profile)
    routes = set()
    for route in create_app().routes:
        assert hasattr(route, "path") and isinstance(route.path, str)
        assert hasattr(route, "methods") and isinstance(route.methods, set)
        if route.path.startswith("/api/"):
            routes.update((method, route.path) for method in route.methods)
    assert routes == {
        (entry["method"], entry["path"]) for entry in contract["web"]
        if entry["path"].startswith("/api/")
    }


def test_web_error_mapping():
    assert STATUS == {error["code"]: error["http"] for error in contracts.http()["errors"]}
