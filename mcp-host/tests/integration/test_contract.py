import json
from pathlib import Path

from mcp_host.main import create_app
from mcp_host.shared.errors import STATUS


CONTRACT = json.loads(
    (Path(__file__).resolve().parents[3] / "contracts/fraud/http.v1.json").read_text("utf8")
)


def test_host_api_matches_web_contract(monkeypatch):
    monkeypatch.setenv("APP_PROFILE", "test")
    routes = {
        (method, route.path) for route in create_app().routes
        if route.path.startswith("/api/") for method in route.methods
    }
    assert routes == {
        (entry["method"], entry["path"]) for entry in CONTRACT["web"]
        if entry["path"].startswith("/api/")
    }


def test_web_error_mapping():
    assert STATUS == {error["code"]: error["http"] for error in CONTRACT["errors"]}
