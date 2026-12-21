import asyncio
import socket
import sys
from pathlib import Path
from secrets import token_urlsafe

import httpx
import pytest
import pytest_asyncio
import uvicorn
from cryptography.hazmat.primitives import serialization

from fastapi.responses import JSONResponse
from gateway import Gateway
from isolated import run_server

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mcp-host/src"))

from main import create_app as create_mocks
from mcp_gateway.main import create_app
from mcp_host.shared.security.cas import CAS


class Channel:
    def __init__(self, gateway, cas, passwords):
        self.server = gateway.server
        self.gateway = gateway
        self.cas = cas
        self.passwords = passwords
        self.host_requests = []
        self.introspections = 0
        self.outage = None

    async def observe(self, request):
        self.host_requests.append(request.url.path)

    async def introspect(self, request, call_next):
        if request.url.path == "/cas/introspect":
            self.introspections += 1
            if request.headers["authorization"] == self.outage:
                return JSONResponse({"code": "dependency_unavailable"}, status_code=503)
        return await call_next(request)

    async def open(self, name, *, direct=False):
        identity = await self.cas.login(name, self.passwords[name])
        return await self.gateway.connect_as(identity.bearer, identity.attention_id, direct=direct)


@pytest.fixture(scope="module")
def authority(tmp_path_factory, registry):
    root = tmp_path_factory.mktemp("channel")
    with socket.socket() as sock, pytest.MonkeyPatch.context() as env:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        service = token_urlsafe()
        with run_server(root, registry, issuer=origin + "/cas", service=service) as server:
            private = root / "private.pem"
            private.write_bytes(server.key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
            ))
            yield server, private, service, origin, sock, env


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def stack(authority):
    server, private, service, origin, sock, monkeypatch = authority
    gateway = Gateway(server, private.parent, monkeypatch)
    host = token_urlsafe()
    passwords = {"cliente-a": token_urlsafe(), "cliente-b": token_urlsafe()}
    for key, value in {
        "FRAUD_PRIVATE_KEY_FILE": str(private),
        "FRAUD_CUSTOMER_A_PASSWORD": passwords["cliente-a"],
        "FRAUD_CUSTOMER_B_PASSWORD": passwords["cliente-b"],
        "FRAUD_HOST_MOCKS_TOKEN": host,
        "FRAUD_SERVER_MOCKS_TOKEN": service,
        "FRAUD_MOCKS_PORT": str(sock.getsockname()[1]),
        "GATEWAY_SECURITY__CAS_URL": origin + "/cas",
        "GATEWAY_SECURITY__OPA_URL": origin + "/opa",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("FRAUD_ADVISOR_PASSWORD", raising=False)
    app = create_app()
    services = create_mocks(security_only=True)
    mocks = uvicorn.Server(uvicorn.Config(services, log_level="error", ws="none"))
    http = httpx.AsyncClient(trust_env=False)
    client = Channel(gateway, CAS(http, origin + "/cas", host), passwords)
    http.event_hooks["request"].append(client.observe)
    services.middleware("http")(client.introspect)
    task = asyncio.create_task(mocks.serve(sockets=[sock]))
    try:
        async with asyncio.timeout(10):
            while not mocks.started and not task.done():
                await asyncio.sleep(.01)
        assert mocks.started
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(trust_env=False) as gateway.upstream,
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8100",
                              trust_env=False) as gateway.http,
            http,
        ):
            yield client
    finally:
        mocks.should_exit = True
        await task


@pytest.fixture
def channel(stack):
    stack.host_requests.clear()
    stack.introspections = 0
    stack.outage = None
    return stack
