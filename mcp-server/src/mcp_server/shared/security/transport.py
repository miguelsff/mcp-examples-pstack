import logging
from time import perf_counter, time
from uuid import uuid4

import httpx
from pydantic import ValidationError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from mcp_server.settings import Settings
from mcp_server.shared.context import Call
from mcp_server.shared.llm.client import LLMClient
from mcp_server.shared.tool import FraudTool

from .cas import CAS
from .identity import Confirmation, Credentials, Failure

logger = logging.getLogger("fraud.server")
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


class GatewayGuard(BaseHTTPMiddleware):
    def __init__(self, app, *, settings: Settings, credentials: Credentials,
                 http: httpx.AsyncClient, tools: list[FraudTool], llm: LLMClient):
        super().__init__(app)
        self.settings = settings
        self.credentials = credentials
        self.issuer = str(settings.security.cas_url).rstrip("/")
        self.tools = {tool.name: tool for tool in tools}
        self.http = http
        self.llm = llm
        self.sessions: dict[str, tuple[tuple[str, str, str], int]] = {}

    async def dispatch(self, request: Request, call_next):
        started = perf_counter()
        trace = uuid4().hex
        rpc_id, operation, result = None, "transport", "denied"
        try:
            identity = self.credentials.authenticate(request.headers, self.issuer)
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
                self.sessions = {k: v for k, v in self.sessions.items() if v[1] > now}
            else:
                binding = self.sessions.get(session_id)
                if not binding or binding[0] != identity.binding or binding[1] <= time():
                    raise Failure("forbidden")
            cas = CAS(self.http, self.issuer, self.credentials.mocks, identity)
            pair = None
            if method == "tools/call":
                params = rpc.get("params")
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
                if operation == "create_claim":
                    if not identity.consent:
                        raise Failure("consent_required")
                    pair = args.pair.model_dump()
            elif method == "tools/list":
                operation = method
                if not isinstance(identity.claims, Confirmation) and not identity.permits("tools:list"):
                    raise Failure("forbidden")
            if identity.consent is not None and operation != "create_claim":
                raise Failure("forbidden")
            await cas.introspect(pair)
            request.state.call = Call(operation, cas, self.settings, self.llm)
            request.state.error = None
            # Mantener las credenciales fuera del contexto que recibe FastMCP.
            private = {b"authorization", b"x-service-authorization", b"x-consent-ref"}
            request.scope["headers"] = [
                (name, value) for name, value in request.scope["headers"]
                if name.lower() not in private
            ]
            response = await call_next(request)
            if response.status_code == 200 and method == "initialize":
                if new_id := response.headers.get("mcp-session-id"):
                    self.sessions[new_id] = identity.binding, identity.claims.exp
            if request.method == "DELETE" and response.status_code < 300:
                self.sessions.pop(session_id, None)
            result = request.state.error or str(response.status_code)
            if result in HTTP_ERRORS or result in RPC_ERRORS:
                return failure(result, rpc_id)
            return response
        except Failure as error:
            result = error.code
            return failure(result, rpc_id)
        finally:
            request.state.call = None
            logger.info("request=%s operation=%s result=%s duration_ms=%.1f",
                        trace, operation, result, (perf_counter() - started) * 1000)
