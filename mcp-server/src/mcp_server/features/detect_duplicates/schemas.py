from pydantic import Field

from mcp_server.shared.models.transaction import Model, Text, Transaction, TransactionPair


class Movements(Model):
    transactions: list[Transaction]


class Candidate(Model):
    pair: TransactionPair
    seconds_apart: float = Field(ge=0)
    reasons: list[Text] = Field(min_length=1, json_schema_extra={"uniqueItems": True})


class Candidates(Model):
    candidates: list[Candidate]
