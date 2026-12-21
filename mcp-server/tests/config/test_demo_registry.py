"""Lo que declara el equipo en Python, antes de cualquier filtro del Gateway."""
import os

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from mcp_server import registry
from mcp_server.registry import build_catalog
from mcp_server.settings import load_settings
from mcp_server.shared.tool import Classification, tool


@pytest.mark.anyio
async def test_mixed_catalog_preserves_title_and_references_in_optional_fields(monkeypatch):
    class Tag(BaseModel):
        name: str

    class Search(BaseModel):
        model_config = ConfigDict(extra="forbid")
        title: str
        tag: Tag | None = None

    async def echo(query, call):
        return query

    search = tool(
        "search", "Search by title.", "catalog:read", Search, Search, echo,
        classification=Classification("read", "public", "low"),
        title="Search", readOnlyHint=True, openWorldHint=False,
    )
    monkeypatch.setattr(registry, "TOOLS", (*registry.TOOLS, search))
    monkeypatch.setenv("APP_PROFILE", "test")
    async with httpx.AsyncClient(trust_env=False) as http:
        catalog = build_catalog(load_settings(), http)
    schema = catalog.schema(search.input_model)
    assert schema["properties"]["title"]["type"] == "string"
    assert schema["properties"]["tag"]["anyOf"] == [{"$ref": "#/$defs/Tag"}, {"type": "null"}]
    assert schema["$defs"]["Tag"]["properties"]["name"]["type"] == "string"


@pytest.mark.anyio
async def test_registered_customer_operations(monkeypatch):
    for name in tuple(os.environ):
        if name.startswith("SERVER_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("APP_PROFILE", "test")
    async with httpx.AsyncClient(trust_env=False) as http:
        catalog = build_catalog(load_settings(), http)
    assert len(catalog.tools) == 5
    assert {
        tool.name: (tool.classification.operation, tool.classification.sensitivity,
                    tool.classification.criticality, tool.scope,
                    tool.ownership_resource is not None, tool.consent_resource is not None)
        for tool in catalog.tools
    } == {
        "get_transactions": ("read", "restricted", "medium", "transactions:read", True, False),
        "detect_duplicates": ("read", "restricted", "medium", "transactions:read", False, False),
        "verify_payment": ("read", "restricted", "medium", "payments:verify", True, False),
        "summarize_case": ("read", "restricted", "medium", "cases:summarize", True, False),
        "create_claim": ("write", "restricted", "high", "claims:create", True, True),
    }
