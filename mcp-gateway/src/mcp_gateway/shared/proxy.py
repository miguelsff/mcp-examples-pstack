import asyncio
import json
import re
from dataclasses import dataclass
from time import time

import httpx
from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from mcp_gateway.features.list_tools import filter_page

FORWARD = ("accept", "content-type", "mcp-session-id", "mcp-protocol-version", "last-event-id")
RELAY = ("content-type", "mcp-session-id", "mcp-protocol-version", "allow", "retry-after")
NOTIFICATIONS = {"notifications/initialized", "notifications/cancelled"}
REQUESTS = {"initialize", "ping", "tools/list", "tools/call"}


@dataclass(frozen=True)
class Session:
    owner: tuple[str, str, str]
    expires: int


async def read_message(request: Request, limit: int) -> dict:
    if request.query_params or "content-encoding" in request.headers:
        raise HTTPException(400, "invalid_request")
    length = request.headers.get("content-length", "0")
    if not length.isdigit() or len(length) > 18:
        raise HTTPException(400, "invalid_length")
    if int(length) > limit:
        raise HTTPException(413, "payload_too_large")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413, "payload_too_large")
        body.extend(chunk)
    if request.method != "POST":
        if body:
            raise HTTPException(400, "invalid_request")
        return {}
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "invalid_media_type")
    try:
        data = json.loads(body.decode("utf-8"))
        json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
    except (ValueError, RecursionError):
        raise HTTPException(400, "invalid_json") from None
    if (
        not isinstance(data, dict) or data.get("jsonrpc") != "2.0"
        or data.keys() - {"jsonrpc", "method", "id", "params"}
        or not isinstance(data.get("method"), str)
        or not isinstance(data.get("params", {}), dict)
    ):
        raise HTTPException(400, "invalid_request")
    if data["method"] in NOTIFICATIONS:
        if "id" in data:
            raise HTTPException(400, "invalid_request")
    elif type(data.get("id")) not in (str, int):
        raise HTTPException(400, "invalid_request")
    else:
        request.state.rpc_id = data["id"]
        if data["method"] not in REQUESTS:
            raise HTTPException(404, "method_not_found")
    return data


class EventStream(StreamingResponse):
    def __init__(self, response: httpx.Response, headers: dict, expires: int):
        self.upstream = response
        self.expires = expires
        super().__init__(self.events(), status_code=response.status_code, headers=headers)

    async def events(self):
        try:
            async with asyncio.timeout(self.expires - time()):
                async for chunk in self.upstream.aiter_bytes():
                    yield chunk
        except (TimeoutError, httpx.HTTPError):
            return

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self.upstream.aclose()


class Proxy:
    def __init__(self, client: httpx.AsyncClient, url: str):
        self.client = client
        self.url = url
        self.sessions: dict[str, Session] = {}

    def check_session(self, method: str, session_id: str | None, session: Session):
        if method == "initialize":
            if session_id is not None:
                raise HTTPException(400, "invalid_request")
            return
        bound = self.sessions.get(session_id)
        if not bound or bound.expires <= time() or bound.owner != session.owner:
            raise HTTPException(403, "forbidden")

    def bind(self, returned: str | None, session: Session):
        if not returned or not re.fullmatch(r"[!-~]+", returned):
            raise HTTPException(502, "invalid_session")
        now = time()
        self.sessions = {k: v for k, v in self.sessions.items() if v.expires > now}
        if returned in self.sessions:
            raise HTTPException(502, "invalid_session")
        self.sessions[returned] = session

    async def forward(
        self, request: Request, headers: dict, message: dict, session: Session, allowed: set[str]
    ) -> Response:
        headers.update({key: request.headers[key] for key in FORWARD if key in request.headers})
        outgoing = httpx.Request(request.method, self.url, headers=headers, json=message or None)
        if request.method == "GET":
            outgoing.extensions["timeout"] = {**self.client.timeout.as_dict(), "read": None}
        async with asyncio.timeout(self.client.timeout.connect):
            response = await self.client.send(outgoing, stream=True)
        stream = False
        try:
            relay = {key: response.headers[key] for key in RELAY if key in response.headers}
            if "X-Request-Id" in headers and "X-Server-Steps" in response.headers:
                relay["X-Server-Steps"] = response.headers["X-Server-Steps"]
            relay["cache-control"] = "no-store"
            media_type = relay.get("content-type", "").split(";")[0].strip().lower()
            method = message.get("method")
            code = response.status_code
            session_id = headers.get("mcp-session-id")
            returned = relay.get("mcp-session-id")
            if returned and method != "initialize" and returned != session_id:
                raise HTTPException(502, "invalid_session")
            if request.method == "DELETE" and (response.is_success or code == 404):
                self.sessions.pop(session_id, None)
            if media_type == "text/event-stream":
                if method in ("initialize", "tools/list"):
                    raise HTTPException(502, "invalid_response")
                stream = True
                return EventStream(response, relay, session.expires)
            content = await response.aread()
            if not response.is_success or method not in ("initialize", "tools/list"):
                return Response(content, status_code=code, headers=relay)
            if media_type != "application/json":
                raise HTTPException(502, "invalid_response")
            payload = response.json()
            if not isinstance(payload, dict) or payload.get("id") != message["id"]:
                raise HTTPException(502, "invalid_response")
            if "error" in payload and "result" not in payload:
                return Response(content, status_code=code, headers=relay)
            if method == "initialize":
                result = payload.get("result")
                if not isinstance(result, dict) or not isinstance(result.get("capabilities"), dict):
                    raise HTTPException(502, "invalid_response")
                # El Inspector activa logging/setLevel si lo anunciamos. Solo publicamos herramientas.
                caps = result["capabilities"]
                result["capabilities"] = {"tools": caps["tools"]} if "tools" in caps else {}
                self.bind(returned, session)
            else:
                filter_page(payload, allowed)
            return JSONResponse(payload, status_code=code, headers=relay)
        except (ValueError, RecursionError):
            raise HTTPException(502, "invalid_response") from None
        finally:
            if not stream:
                await response.aclose()
