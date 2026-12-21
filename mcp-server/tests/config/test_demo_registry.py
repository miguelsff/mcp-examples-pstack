"""Lo que declara el equipo en Python, antes de cualquier filtro del Gateway."""
import os

import httpx
import pytest

from mcp_server.registry import build_catalog
from mcp_server.settings import load_settings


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
        "get_transactions": ("read", "confidential", "medium", "transactions:read", True, False),
        "detect_duplicates": ("read", "confidential", "medium", "transactions:read", False, False),
        "verify_payment": ("read", "confidential", "medium", "payments:verify", True, False),
        "summarize_case": ("read", "confidential", "medium", "cases:summarize", True, False),
        "create_claim": ("write", "confidential", "high", "claims:create", True, True),
    }
