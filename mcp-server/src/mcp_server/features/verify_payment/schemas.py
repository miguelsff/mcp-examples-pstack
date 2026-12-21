from mcp_server.shared.models.transaction import Verification as Verification
from mcp_server.shared.models.transaction import Model, TransactionPair


class Payment(Model):
    pair: TransactionPair
