"""Validación del adaptador con resultados controlados, sin mock HTTP compartido."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from mcp_client.domain.errors import ToolContractError, ToolTransportError
from mcp_client.infrastructure.mcp.agent_tools_client import AgentFrameworkToolsClient


@pytest.mark.parametrize(
    "result",
    [
        [],
        [SimpleNamespace(text="not-json")],
        [SimpleNamespace(text=None)],
        [SimpleNamespace(text='{"result": null}')],
        [SimpleNamespace(text='{"result": 42}')],
        [SimpleNamespace(text="{}")],
        [SimpleNamespace(text='{"result": [{"id": "only-id"}]}')],
        [SimpleNamespace(text="[]")],
        [SimpleNamespace(text="{}"), SimpleNamespace(text="{}")],
    ],
)
async def test_invalid_list_response_raises_own_contract_error(result):
    tool = SimpleNamespace(call_tool=AsyncMock(return_value=result))
    client = AgentFrameworkToolsClient(tool)
    with pytest.raises(ToolContractError, match="incumple el contrato"):
        await client.get_customer_accounts("CUST-0001")


@pytest.mark.parametrize(
    "value", ["null", "42", "{}", '{"result": null}', '{"result": 42}']
)
async def test_invalid_scalar_is_not_silently_converted_to_text(value):
    client = AgentFrameworkToolsClient(
        SimpleNamespace(call_tool=AsyncMock(return_value=value))
    )
    with pytest.raises(ToolContractError):
        await client.get_card_status("CARD-0001")


async def test_transport_error_does_not_expose_original_message():
    client = AgentFrameworkToolsClient(
        SimpleNamespace(call_tool=AsyncMock(side_effect=OSError("private-token")))
    )
    with pytest.raises(ToolTransportError) as error:
        await client.get_account_balance("ACC-0001")
    assert "private-token" not in str(error.value)
