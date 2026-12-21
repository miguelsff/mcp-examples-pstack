from typing import Literal

from pydantic import Field
from pydantic.experimental.missing_sentinel import MISSING

from mcp_server.shared.models.transaction import Model, Text, TransactionPair


class ClaimRequest(Model):
    pair: TransactionPair
    verification_id: Text | MISSING = MISSING
    summary: Text | MISSING = MISSING


class Claim(Model):
    claim_id: Text = Field(pattern=r"^REC-[0-9]+$")
    status: Literal["pending_review", "resolved_no_duplicate", "awaiting_confirmation", "reversed"]
