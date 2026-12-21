import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from mcp_gateway.features.call_tool import publications
from mcp_gateway.settings import load_settings
from mcp_gateway.features.list_tools import filter_page


def test_exact_permission_matrix():
    contract = Path(__file__).resolve().parents[3] / "contracts" / "fraud" / "http.v1.json"
    permissions = json.loads(contract.read_text(encoding="utf-8"))["mcp"]["permissions"]
    tools = publications(load_settings().security.publication_file)
    assert {name: (rule.scope, rule.purpose) for name, rule in tools.items()} == {
        name: (permission["scope"], permission["purpose"])
        for name, permission in permissions.items()
    }


def test_empty_filtered_page_preserves_next_cursor_and_metadata():
    page = {"result": {"tools": [{"name": "reverse_transaction"}], "nextCursor": "c2", "_meta": {}}}
    filter_page(page, {"verify_payment"})
    assert page == {"result": {"tools": [], "nextCursor": "c2", "_meta": {}}}


@pytest.mark.parametrize("page", [{}, {"result": None}, {"result": {"tools": "invalid"}}])
def test_malformed_catalog_is_blocked(page):
    with pytest.raises(HTTPException) as error:
        filter_page(page, {"verify_payment"})
    assert error.value.status_code == 502
