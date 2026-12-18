"""Contrato completo del SDK; no construye recursos ni reescribe el snapshot."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

from mcp_server.infrastructure.mcp.server import create_server

CONTRACT = Path(__file__).resolve().parents[4] / "contracts/tools.v1.json"


async def test_tool_contract_and_annotations(monkeypatch):
    build = AsyncMock(side_effect=AssertionError("no crear recursos para metadatos"))
    monkeypatch.setattr("mcp_server.infrastructure.mcp.server.build_container", build)
    tools = await create_server().list_tools()
    actual = {
        "contract_version": 1,
        "tools": [
            tool.model_dump(
                mode="json",
                by_alias=True,
                include={
                    "name",
                    "description",
                    "annotations",
                    "input_schema",
                    "output_schema",
                },
                exclude_none=True,
            )
            for tool in sorted(tools, key=lambda tool: tool.name)
        ],
    }
    assert actual == json.loads(CONTRACT.read_text(encoding="utf-8"))
    assert len(tools) == 7
    for tool in tools:
        assert tool.input_schema and tool.output_schema and tool.description
        assert "ctx" not in tool.input_schema.get("properties", {})
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
        assert tool.annotations.open_world_hint is (
            tool.name != "calculate_installment"
        )
    build.assert_not_called()
