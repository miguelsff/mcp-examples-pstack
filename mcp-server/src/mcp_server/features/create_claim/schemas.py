from typing import Literal

from pydantic import Field

from mcp_server.shared.models.transaction import ClaimRequest as ClaimRequest
from mcp_server.shared.models.transaction import Model, Text


class Claim(Model):
    claim_id: Text = Field(pattern=r"^REC-[0-9]+$")
    status: Literal["awaiting_confirmation"]
