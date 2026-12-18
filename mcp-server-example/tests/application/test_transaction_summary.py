"""Tests del resumen de movimientos vía LLM."""

from __future__ import annotations

from mcp_server.application.transaction_summary import (
    NO_MOVEMENTS_MESSAGE,
    summarize_transactions,
)


async def test_summarize_transactions_returns_generator_response(
    summary_generator, account_movements
):
    result = await summarize_transactions(summary_generator, account_movements)

    assert result == summary_generator.response
    assert summary_generator.calls == [account_movements]


async def test_summarize_transactions_empty_list_skips_generator(summary_generator):
    result = await summarize_transactions(summary_generator, [])

    assert result == NO_MOVEMENTS_MESSAGE
    assert summary_generator.calls == []
