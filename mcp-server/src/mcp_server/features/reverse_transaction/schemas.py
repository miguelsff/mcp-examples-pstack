from mcp_server.shared.models.transaction import Credit, Currency, Model, Text


class ReversalRequest(Model):
    claim_id: Text


class Reversal(Model):
    reversal_id: Text
    amount: Credit
    currency: Currency
