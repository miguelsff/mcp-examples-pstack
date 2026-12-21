import logging
from contextlib import asynccontextmanager
from time import perf_counter

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from mcp_gateway.features.call_tool import authorize_call
from mcp_gateway.features.list_tools import visible_tools
from mcp_gateway.settings import Settings, load_settings
from mcp_gateway.shared.clients import Policy
from mcp_gateway.shared.proxy import Proxy, Session, read_message
from mcp_gateway.shared.security import Credentials
from mcp_gateway.shared.tracing import Trace


async def reject(request: Request, exc: HTTPException) -> Response:
    headers = {"cache-control": "no-store"}
    rpc_id = getattr(request.state, "rpc_id", None)
    errors = {"forbidden": -32003, "invalid_input": -32602, "method_not_found": -32601}
    if rpc_id is not None and exc.detail in errors:
        return JSONResponse({
            "jsonrpc": "2.0", "id": rpc_id,
            "error": {"code": errors[exc.detail], "message": exc.detail},
        }, headers=headers)
    if rpc_id is not None and exc.detail == "consent_required":
        return JSONResponse({
            "jsonrpc": "2.0", "id": rpc_id,
            "result": {"isError": True, "content": [{"type": "text", "text": exc.detail}]},
        }, headers=headers)
    if exc.status_code == 401:
        headers["www-authenticate"] = "Bearer"
    return JSONResponse({"code": exc.detail}, status_code=exc.status_code, headers=headers)


def create_app(
    settings: Settings | None = None, *, transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    settings = settings or load_settings()
    credentials = Credentials.load()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(
            timeout=settings.proxy.timeout_seconds, trust_env=False, transport=transport
        ) as client:
            app.state.proxy = Proxy(client, str(settings.proxy.server_url))
            yield

    app = FastAPI(
        lifespan=lifespan, openapi_url=None, redirect_slashes=False,
        exception_handlers={HTTPException: reject},
    )

    @app.api_route(settings.http.path, methods=["POST", "GET", "DELETE"])
    async def tools(request: Request) -> Response:
        identity, attention = credentials.authenticate(
            request, str(settings.security.cas_url), local=settings.profile != "prod",
        )
        from_host = identity.application == "host"
        trace = Trace.from_host(request, local=settings.profile != "prod") if from_host else Trace("")
        start = perf_counter()
        try:
            message = await read_message(request, settings.limits.max_body_bytes)
            method = message.get("method", "")
            session = Session((identity.sub, identity.sid, attention), identity.exp)
            proxy: Proxy = app.state.proxy
            proxy.check_session(method, request.headers.get("mcp-session-id"), session)
            if "x-consent-ref" in request.headers and (not from_host or method != "tools/call"):
                raise HTTPException(403, "forbidden")
        except HTTPException as error:
            operation = "body_limit" if error.status_code == 413 else "validate"
            trace.record("Gateway", operation, start, "denied")
            return trace.publish(await reject(request, error))
        params = message.get("params", {})
        headers = {"authorization": request.headers["authorization"], "x-attention-id": attention}
        if trace.request_id:
            headers["X-Request-Id"] = trace.request_id
        if "x-consent-ref" in request.headers:
            headers["x-consent-ref"] = request.headers["x-consent-ref"]
        policy = Policy(
            proxy.client, settings.security,
            {**headers, "x-service-authorization": credentials.mocks}, attention, trace, identity.application,
        )
        allowed: set[str] = set()
        try:
            if method == "tools/call":
                with trace.check("Gateway", "authorize"):
                    await authorize_call(policy, identity, params)
            elif method == "tools/list":
                with trace.check("Gateway", "tools/list"):
                    await policy.introspect(identity)
                    allowed = await visible_tools(policy, identity, params)
            else:
                await policy.introspect(identity)
        except HTTPException as error:
            return trace.publish(await reject(request, error))
        headers["x-service-authorization"] = credentials.server
        start = perf_counter()
        try:
            response = await proxy.forward(request, headers, message, session, allowed)
        except (httpx.HTTPError, TimeoutError, HTTPException) as exc:
            error = exc if isinstance(exc, HTTPException) else HTTPException(503, "upstream_unavailable")
            trace.record("Gateway", "forward", start, "error")
            return trace.publish(await reject(request, error))
        if method in ("tools/call", "tools/list"):
            return trace.publish(response)
        return response

    return app


if __name__ == "__main__":
    config = load_settings()
    logging.basicConfig(level=config.logging.level)
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    uvicorn.run(
        create_app(config), host=config.http.host, port=config.http.port,
        log_level=config.logging.level.lower(), proxy_headers=False, access_log=False,
    )
