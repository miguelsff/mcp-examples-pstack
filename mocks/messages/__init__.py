from cas.models import Failure, Input, Text, require


class Notification(Input):
    claim_id: Text
    request_id: Text
    recipient_ref: Text
    template: Text
    template_data: dict[str, str]


class Messages:
    def __init__(self):
        self._sent: dict[tuple[str, str], tuple[Notification, dict]] = {}

    def send(self, data: Notification, context: dict) -> dict:
        require(data.model_dump(exclude={"claim_id", "request_id"}) == context)
        key = data.claim_id, data.request_id
        if key not in self._sent:
            receipt = {"notification_id": f"NOT-{len(self._sent) + 1:04}", "status": "sent"}
            self._sent[key] = data, receipt
        original, receipt = self._sent[key]
        require(original == data)
        return receipt

    def find(self, claim_id: str, request_id: str | None) -> dict:
        for (claim, request), (_, receipt) in reversed(self._sent.items()):
            if claim == claim_id and (request_id is None or request_id == request):
                return receipt
        raise Failure("not_found", 404)
