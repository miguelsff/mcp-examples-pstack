"""Diagnóstico efímero del chat local. Nunca recibir parámetros ni textos de errores."""
import json
import logging
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from time import perf_counter
from uuid import uuid4

import httpx
from fastapi import Request

from mcp_host.shared.errors import Failure

logger = logging.getLogger(__name__)


@dataclass
class Trace:
    request_id: str = field(default_factory=lambda: uuid4().hex)
    # Acotar la cabecera sin descartar el último paso (incluido un rechazo).
    steps: deque = field(default_factory=lambda: deque(maxlen=96))
    resumed_at: float = field(default_factory=perf_counter)

    def record(self, component: str, operation: str, elapsed: float, result: str):
        self.steps.append((component, operation, elapsed, result))
        self.resumed_at = perf_counter()


_current: ContextVar[Trace | None] = ContextVar("chat_trace", default=None)
_CHAT = {"/api/chat/messages": "messages", "/api/chat/consent": "consent"}
_OPERATIONS = {
    "Gateway": {"authorize", "tools/list", "forward"},
    "OPA": {"list", "call"},
    "CAS": {"introspect", "context", "exchange"},
    "Foundry": {"summary"},
    "Ollama": {"summary"},
    "Server": {"tools/list", "validate", "ownership", "execute"},
    "API": {"bank:read", "bank:claims:create", "bank:claims:read", "bank:reverse",
            "payments:verify", "messages:send", "messages:read"},
}


async def trace_chat(request: Request, call_next):
    operation = _CHAT.get(request.scope["path"])
    if not operation or request.method != "POST":
        return await call_next(request)
    trace = Trace()
    token = _current.set(trace)
    start = perf_counter()
    try:
        response = await call_next(request)
        duration = round((perf_counter() - start) * 1000, 2)
        result = "ok" if response.status_code < 400 else "denied" if response.status_code < 500 else "error"
        steps = [("Host", operation, duration, result), *trace.steps]
        for component, op, ms, outcome in steps:
            logger.info("request=%s component=%s operation=%s result=%s duration_ms=%.2f",
                        trace.request_id, component, op, outcome, ms)
        response.headers["X-Request-Id"] = trace.request_id
        response.headers["X-Trace-Steps"] = json.dumps(steps, separators=(",", ":"))
        return response
    finally:
        _current.reset(token)


@contextmanager
def foundry_proposal():
    start = perf_counter()
    result = "error"
    try:
        yield
        result = "ok"
    finally:
        if trace := _current.get():
            trace.record("Foundry", "proposal", round((perf_counter() - start) * 1000, 2), result)


def host_failure(error: Failure):
    trace = _current.get()
    if not trace or (trace.steps and trace.steps[-1][-1] in ("denied", "error")):
        return
    # La decisión es del Host, no del último servicio que respondió correctamente.
    elapsed = round((perf_counter() - trace.resumed_at) * 1000, 2)
    trace.record("Host", error.code, elapsed, "denied" if error.status < 500 else "error")


def denied(operation: str, start: float):
    if trace := _current.get():
        trace.record("Host", operation, round((perf_counter() - start) * 1000, 2), "denied")


async def propagate(request: httpx.Request):
    if trace := _current.get():
        request.headers["X-Request-Id"] = trace.request_id


async def service_call(http: httpx.AsyncClient, request: httpx.Request) -> httpx.Response:
    trace = _current.get()
    operation = {
        "/cas/introspect": ("CAS", "introspect"),
        "/cas/consents": ("CAS", "consents"),
        "/foundry/scenarios": ("Foundry", "scenarios"),
    }.get(request.url.path)
    start = perf_counter()
    result = "error"
    try:
        response = await http.send(request, auth=None, follow_redirects=False)
        result = "ok" if response.is_success else "error"
        if response.status_code in (401, 403, 404, 409, 422):
            result = "denied"
        return response
    finally:
        if trace and operation:
            trace.record(*operation, round((perf_counter() - start) * 1000, 2), result)


def collect(response: httpx.Response, tools: set[str]):
    trace = _current.get()
    if not trace or "X-Gateway-Steps" not in response.headers:
        return
    name = response.request.extensions.get("trace_tool")
    for header in ("X-Gateway-Steps", "X-Server-Steps"):
        _append(trace, response.headers.get(header, "[]"), name if name in tools else None)


def _append(trace: Trace, header: str, tool: str | None):
    # No propagar cabeceras de otra aplicación al navegador. Proyectar cada campo.
    try:
        events = json.loads(header)
        for component, operation, duration, result in events:
            if operation not in _OPERATIONS.get(component, set()):
                continue
            if type(duration) not in (int, float) or not 0 <= duration < 3600000:
                continue
            if result not in ("ok", "denied", "error", "hidden"):
                continue
            if component == "API":
                service, operation = operation.split(":", 1)
                component = service.title()
            if component in ("Gateway", "Server") and operation != "tools/list" and tool:
                operation += " " + tool
            trace.record(component, operation, duration, result)
    except (ValueError, TypeError, RecursionError):
        pass
