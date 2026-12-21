import logging
from dataclasses import dataclass, field, replace
from time import perf_counter, time

import httpx
from pydantic import ValidationError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from mcp_server.settings import Settings
from mcp_server.shared.context import Handoff
from mcp_server.shared.tool import Catalog
from mcp_server.shared.tracing import Trace

from .cas import CAS
from .identity import Credentials, Failure

logger = logging.getLogger(__name__)
HTTP_ERRORS = {"invalid_credentials": 401, "dependency_unavailable": 503}
RPC_ERRORS = {"invalid_input": -32602, "forbidden": -32003}


def failure(code: str, rpc_id):
    if code in HTTP_ERRORS or rpc_id is None:
        return JSONResponse({"code": code}, status_code=HTTP_ERRORS.get(code, 403))
    payload = {"jsonrpc": "2.0", "id": rpc_id}
    if code in RPC_ERRORS:
        payload["error"] = {"code": RPC_ERRORS[code], "message": code}
    else:
        payload["result"] = {"isError": True, "content": [{"type": "text", "text": code}]}
    return JSONResponse(payload)


@dataclass
class Session:
    owner: tuple[str, str, str]
    expires: int
    handoff: Handoff = field(default_factory=Handoff)

    def next_call(self, params: object) -> tuple[object | None, Handoff]:
        # Rotar antes de esperar al CAS: dos llamadas no pueden consumir el mismo resultado.
        previous, self.handoff = self.handoff, Handoff()
        meta = params.get("_meta") if isinstance(params, dict) else None
        reuse = isinstance(meta, dict) and meta.get("mcp-examples-pstack/usePreviousResult") is True
        return previous.value if reuse else None, self.handoff


class GatewayGuard(BaseHTTPMiddleware):
    def __init__(self, app, *, settings: Settings, credentials: Credentials,
                 http: httpx.AsyncClient, catalog: Catalog):
        super().__init__(app)
        self.credentials = credentials
        self.issuer = str(settings.security.cas_url).rstrip("/")
        self.local = settings.profile != "prod"
        self.context_timeout = settings.security.context_timeout_seconds
        self.tools = {tool.name: tool for tool in catalog.tools}
        self.http = http
        self.context = catalog.context
        self.sessions: dict[str, Session] = {}

    async def dispatch(self, request: Request, call_next):
        started = perf_counter()
        trace = Trace()
        rpc_id, operation, result = None, "transport", "denied"
        failed = None
        try:
            identity = self.credentials.authenticate(request.headers, self.issuer)
            if self.local:
                trace.accept(request.headers.getlist("X-Request-Id"))
            session_id = request.headers.get("mcp-session-id")
            if request.method == "POST":
                try:
                    rpc = await request.json()
                except ValueError:
                    return JSONResponse({"code": "invalid_input"}, status_code=400)
                if not isinstance(rpc, dict):
                    return JSONResponse({"code": "invalid_input"}, status_code=400)
            else:
                rpc = {}
            rpc_id = rpc.get("id")
            method = rpc.get("method")
            if method == "initialize":
                if session_id is not None:
                    raise Failure("forbidden")
                now = time()
                self.sessions = {k: v for k, v in self.sessions.items() if v.expires > now}
                binding = Session(identity.binding, identity.claims.exp)
            else:
                binding = self.sessions.get(session_id) if session_id else None
                if not binding or binding.owner != identity.binding or binding.expires <= time():
                    raise Failure("forbidden")
            cas = CAS(self.http, self.issuer, self.credentials.service, identity, trace, self.context_timeout)
            resource = None
            transition = None
            if method == "tools/call":
                params = rpc.get("params")
                transition = binding.next_call(params)
                if not isinstance(params, dict) or not isinstance(params.get("name"), str):
                    raise Failure("invalid_input")
                tool = self.tools.get(params["name"])
                if not tool or not identity.permits(tool.scope):
                    raise Failure("forbidden")
                operation = tool.name
                try:
                    args = tool.input_model.model_validate(params.get("arguments", {}))
                except ValidationError:
                    raise Failure("invalid_input") from None
                request.state.validated = args
                if tool.consent_resource is not None:
                    if not identity.consent:
                        raise Failure("consent_required")
                    resource = tool.consent_resource(args)
                    if not resource:
                        raise Failure("consent_required")
            elif method == "tools/list":
                operation = method
                if not identity.permits("tools:list"):
                    raise Failure("forbidden")
            if identity.consent is not None and resource is None:
                raise Failure("forbidden")
            await cas.introspect(resource)
            call = self.context(operation, cas)
            if transition is not None:
                previous, outgoing = transition
                call = replace(call, previous=previous, handoff=outgoing)
            request.state.call = call
            request.state.error = None
            # Mantener las credenciales fuera del contexto que recibe FastMCP.
            private = {b"authorization", b"x-service-authorization", b"x-consent-ref"}
            request.scope["headers"] = [
                (name, value) for name, value in request.scope["headers"]
                if name.lower() not in private
            ]
            if method == "tools/list":
                with trace.step("Server", "tools/list"):
                    response = await call_next(request)
            else:
                response = await call_next(request)
            if response.status_code == 200 and method == "initialize":
                if new_id := response.headers.get("mcp-session-id"):
                    self.sessions[new_id] = binding
            if request.method == "DELETE" and session_id and response.status_code < 300:
                self.sessions.pop(session_id, None)
            failed = request.state.error
            result = failed.code if failed else str(response.status_code)
            if result in HTTP_ERRORS or result in RPC_ERRORS:
                response = failure(result, rpc_id)
            if method in ("tools/list", "tools/call"):
                return trace.publish(response)
            return response
        except Failure as error:
            failed = error
            result = error.code
            trace.validation_failed(started, error)
            return trace.publish(failure(result, rpc_id))
        finally:
            request.state.call = None
            duration = (perf_counter() - started) * 1000
            if failed:
                logger.warning("request=%s component=Server operation=%s result=%s "
                               "duration_ms=%.1f classification=%s",
                               trace.request_id, operation, result, duration,
                               "transient" if failed.transient else "permanent")
            else:
                logger.info("request=%s component=Server operation=%s result=%s duration_ms=%.1f",
                            trace.request_id, operation, result, duration)
