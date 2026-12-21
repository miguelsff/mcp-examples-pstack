"""Una decisión por petición. Sin parámetros MCP, nombres propuestos ni mensajes de error."""
import json
import logging
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from time import perf_counter

from fastapi import HTTPException, Request, Response

logger = logging.getLogger(__name__)


@dataclass
class Decision:
    result: str = "ok"


@dataclass
class Trace:
    request_id: str
    steps: list = field(default_factory=list)

    @classmethod
    def from_host(cls, request: Request, *, local: bool):
        ids = request.headers.getlist("X-Request-Id")
        if local and len(ids) == 1 and re.fullmatch("[a-f0-9]{32}", ids[0]):
            return cls(ids[0])
        return cls("")

    @contextmanager
    def check(self, component: str, operation: str):
        start = perf_counter()
        decision = Decision()
        try:
            yield decision
        except HTTPException as error:
            decision.result = "denied" if error.status_code < 500 else "error"
            raise
        finally:
            self.record(component, operation, start, decision.result)

    def record(self, component: str, operation: str, start: float, result: str):
        if self.request_id:
            elapsed = round((perf_counter() - start) * 1000, 2)
            self.steps.append((component, operation, elapsed, result))
            logger.info("request=%s component=%s operation=%s result=%s duration_ms=%.2f",
                        self.request_id, component, operation, result, elapsed)

    def publish(self, response: Response):
        if self.request_id:
            response.headers["X-Gateway-Steps"] = json.dumps(self.steps[-64:], separators=(",", ":"))
        return response
