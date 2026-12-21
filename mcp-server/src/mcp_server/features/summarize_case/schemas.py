from typing import Literal

from pydantic.experimental.missing_sentinel import MISSING

from mcp_server.shared.llm.client import Source
from mcp_server.shared.models.transaction import Model, Text, TransactionPair


class Case(Model):
    pair: TransactionPair
    verification_id: Text | MISSING = MISSING
    expected_verdict: Literal["confirmed", "distinct", "inconclusive"] | MISSING = MISSING


class Summary(Model):
    summary: Text
    source: Source
