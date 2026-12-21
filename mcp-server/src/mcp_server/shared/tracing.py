"""Metadatos de una sola solicitud. Los objetos de negocio no son eventos."""
import json
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from time import perf_counter
from uuid import uuid4

from .errors import Failure


def failure_result(error: Failure) -> str:
    technical = {"dependency_unavailable", "upstream_unavailable", "outcome_unknown"}
    return "error" if error.transient or error.code in technical else "denied"


@dataclass
class Trace:
    request_id: str = field(default_factory=lambda: uuid4().hex)
    steps: list = field(default_factory=list)
    local: bool = False

    def accept(self, ids: list[str]):
        if len(ids) == 1 and re.fullmatch("[a-f0-9]{32}", ids[0]):
            self.request_id = ids[0]
            self.local = True

    def validation_failed(self, start: float, error: Failure):
        elapsed = round((perf_counter() - start) * 1000, 2)
        self.steps.append(("Server", "validate", elapsed, failure_result(error)))

    @contextmanager
    def step(self, component: str, operation: str):
        start = perf_counter()
        result = "error"
        try:
            yield
            result = "ok"
        except Failure as exc:
            result = failure_result(exc)
            raise
        finally:
            self.steps.append((component, operation, round((perf_counter() - start) * 1000, 2), result))

    def publish(self, response):
        if self.local:
            response.headers["X-Server-Steps"] = json.dumps(self.steps[-64:], separators=(",", ":"))
        return response
