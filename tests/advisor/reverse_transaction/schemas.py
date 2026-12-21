from mcp_server.shared.models.transaction import Currency, Model, Text

from ..security import Credit


class ReversalRequest(Model):
    claim_id: Text


class Reversal(Model):
    reversal_id: Text
    amount: Credit
    currency: Currency
