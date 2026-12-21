from typing import Literal

from pydantic.experimental.missing_sentinel import MISSING

from mcp_server.shared.models.transaction import Model, Text, TransactionPair


class Payment(Model):
    pair: TransactionPair


class Verification(Model):
    verdict: Literal["confirmed", "distinct", "inconclusive"]
    verification_id: Text | MISSING = MISSING
