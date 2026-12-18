"""Límites exactos y exceso: nunca se truncan movimientos de forma silenciosa."""

import json

import pytest
from mcp import Client
from mcp_server.infrastructure.bootstrap import Container
from mcp_server.infrastructure.mcp.server import create_server
from mcp_server.infrastructure.mcp.tools._dto import SummaryMovementDTO


def movement(**changes):
    data = {
        "id": "MOV-1",
        "date": "2025-01-01T00:00:00",
        "description": "dato",
        "amount": "10.00",
        "type": "credito",
        "balance_after": None,
    }
    return data | changes


def payload_at_size(size):
    data = [movement(description="a" * 500) for _ in range(100)]

    def encoded_size():
        normalized = [
            SummaryMovementDTO.model_validate(item).model_dump(mode="json")
            for item in data
        ]
        return len(
            json.dumps(normalized, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            )
        )

    remaining = size - encoded_size()
    assert 0 <= remaining <= 50_000
    for item in data:
        count = min(500, remaining)
        item["description"] = "é" * count + "a" * (500 - count)
        remaining -= count
    assert encoded_size() == size
    return data


@pytest.mark.parametrize(
    "data,accepted",
    [
        ([movement()] * 100, True),
        ([movement()] * 101, False),
        ([movement(description="a" * 500)], True),
        ([movement(description="a" * 501)], False),
        (payload_at_size(65_536), True),
        (payload_at_size(65_537), False),
        ([movement(amount="0")], False),
        ([movement(amount="NaN")], False),
        ([movement(type="unknown")], False),
        ([movement(date="invalid")], False),
    ],
)
async def test_summary_boundaries(
    accounts_api, cards_api, summary_generator, data, accepted
):
    server = create_server(
        container=Container(accounts_api, cards_api, summary_generator)
    )
    async with Client(server) as client:
        result = await client.call_tool("summarize_transactions", {"movements": data})
    assert result.is_error is not accepted
    assert len(summary_generator.calls) == int(accepted)
    if accepted:
        assert len(summary_generator.calls[0]) == len(data)
    else:
        assert json.loads(result.content[0].text)["error"]["code"] == "INVALID_ARGUMENT"
