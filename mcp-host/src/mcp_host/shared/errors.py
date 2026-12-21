STATUS = {
    "invalid_credentials": 401,
    "forbidden": 403,
    "csrf_failed": 403,
    "not_found": 404,
    "invalid_input": 422,
    "proposal_stale": 409,
    "consent_required": 403,
    "claim_not_reversible": 409,
    "dependency_unavailable": 503,
    "upstream_unavailable": 503,
    "outcome_unknown": 503,
}


class Failure(Exception):
    def __init__(self, code: str):
        self.code = code if code in STATUS else "upstream_unavailable"
        self.status = STATUS[self.code]
        super().__init__(self.code)


class LostConfirmationReply(Failure):
    def __init__(self):
        super().__init__("outcome_unknown")
