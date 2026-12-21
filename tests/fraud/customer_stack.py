"""Clientes del Host, Gateway, Server y simuladores en puertos locales efímeros."""
import asyncio
import os
import socket
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from secrets import token_urlsafe

import httpx
import jwt
import pytest_asyncio
import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "mcp-server/src"))
sys.path.insert(0, str(ROOT / "mcp-host/src"))
sys.path.insert(0, str(ROOT / "mcp-gateway/tests/integration"))

from isolated_stack import _write_test_keys
from gateway import Session
from bank import Ledger
from main import create_app as create_mocks
from mcp_gateway.main import create_app as create_gateway
from mcp_host.settings import McpSettings
from mcp_host.shared.mcp_client.client import Gateway
from mcp_host.shared.security.cas import CAS

# Ejemplos de la demo, independientes de las políticas y del catálogo del Server.
READS = frozenset({"get_transactions", "detect_duplicates", "verify_payment", "summarize_case"})
PAIR_A = {"original_id": "MOV-1002", "disputed_id": "MOV-1007"}
PAIR_B = {"original_id": "MOV-2001", "disputed_id": "MOV-2002"}


@asynccontextmanager
async def serve(app, sock):
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        async with asyncio.timeout(10):
            while not server.started and not task.done():
                await asyncio.sleep(.01)
        assert server.started
        yield
    finally:
        server.should_exit = True
        await task


def origin(sock):
    sock.bind(("127.0.0.1", 0))
    return f"http://127.0.0.1:{sock.getsockname()[1]}"


class Customers:
    def __init__(self, http, mocks, gateway, passwords, bank_entries):
        self.mocks = mocks
        self.gateway = gateway
        self.cas = CAS(http, mocks + "/cas", os.environ["FRAUD_HOST_MOCKS_TOKEN"])
        self.host = Gateway(
            McpSettings(
                gateway_url=gateway, timeout_seconds=5, scenario_reads=("get_transactions", "detect_duplicates"),
            ),
            os.environ["FRAUD_HOST_GATEWAY_TOKEN"],
        )
        self.passwords = passwords
        self.requests = []
        self.bank_reads = []
        self.received = []
        self.calls = []
        self.payment_pairs = []
        self.foundry_requests = []
        self.summary_requests = []
        self.overrides = {}
        self.delay = {}
        self.reply_delay = {}
        self.products = {"CUS-0001": {"CARD-0001"}, "CUS-0002": {"CARD-0002"}}
        self.ledger = Ledger(products=self.products, entries=bank_entries)

    async def login(self, username):
        return await self.cas.login(username, self.passwords[username])

    async def channel_session(self, http, actor):
        session = Session(http, {
            "Authorization": "Bearer " + actor.bearer, "X-Attention-Id": actor.attention_id,
            "X-Service-Authorization": os.environ["FRAUD_HOST_GATEWAY_TOKEN"],
            "Accept": "application/json, text/event-stream",
        }, self.gateway)
        await session.initialize()
        return session

    async def observe(self, request, call_next):
        # Una instalación puede publicar estos simuladores bajo un prefijo de ruta.
        path = request.url.path
        if path.startswith("/demo/"):
            path = request.scope["path"] = path.removeprefix("/demo")
        self.received.append((path, request.headers.get("X-Request-Id")))
        if path == "/opa/decision":
            decision = await request.json()
            if decision["action"] == "call":
                self.calls.append(decision["tool"])
        if path == "/payments/verify" and path not in self.delay:
            self.payment_pairs.append((await request.json())["pair"])
        if path == "/foundry/scenarios":
            self.foundry_requests.append((request.method, request.url.query, len(await request.body())))
        if path == "/foundry/summary":
            self.summary_requests.append(await request.json())
            assert request.method == "POST" and not request.url.query
        if path.startswith("/foundry/"):
            assert not {"authorization", "cookie", "x-service-authorization"} & set(request.headers)
        if path in ("/cas/exchange/mcp", "/cas/context", "/cas/exchange", "/bank/transactions", "/payments/verify"):
            token = request.headers["authorization"].removeprefix("Bearer ")
            claims = jwt.decode(token, options={"verify_signature": False})
            self.requests.append((path, claims["sub"], claims["aud"], claims["scope"]))
            if path == "/bank/transactions":
                self.bank_reads.append((request.method, claims["tool"], dict(request.query_params)))
                assert 0 < claims["exp"] - claims["iat"] <= 30
        if path in self.overrides:
            response = self.overrides[path]
            return response.pop(0) if isinstance(response, list) else response
        if path in self.delay:
            await asyncio.sleep(self.delay[path])
        response = await call_next(request)
        if path in self.reply_delay:
            await asyncio.sleep(self.reply_delay[path])
        return response


@pytest_asyncio.fixture
async def customers(tmp_path, monkeypatch, request, bank_entries):
    from mcp_server.server import create_app as create_server

    overrides = getattr(request, "param", {})
    async with customer_services(tmp_path, monkeypatch, bank_entries, overrides) as (stack, server):
        async with serve(create_server(), server):
            yield stack


@asynccontextmanager
async def customer_services(tmp_path, monkeypatch, bank_entries=None, overrides=None):
    for key in tuple(os.environ):
        if key.startswith(("SERVER_", "GATEWAY_", "FRAUD_")) or key == "OPA_POLICY_FILE":
            monkeypatch.delenv(key)
    private, public = _write_test_keys(tmp_path)
    passwords = {"cliente-a": token_urlsafe(), "cliente-b": token_urlsafe()}
    with socket.socket() as backend, socket.socket() as server, socket.socket() as gateway:
        mocks = origin(backend)
        url = origin(server) + "/mcp"
        audience = origin(gateway) + "/tools"
        for name, value in {
            "APP_PROFILE": "test", "FRAUD_MCP_AUDIENCE": audience,
            "FRAUD_PRIVATE_KEY_FILE": private, "FRAUD_PUBLIC_KEY_FILE": public,
            "FRAUD_CUSTOMER_A_PASSWORD": passwords["cliente-a"],
            "FRAUD_CUSTOMER_B_PASSWORD": passwords["cliente-b"],
            "FRAUD_MOCKS_PORT": str(backend.getsockname()[1]),
            "SERVER_SECURITY__CAS_URL": mocks + "/cas", "SERVER_CLIENTS__BANK_URL": mocks + "/bank",
            "SERVER_CLIENTS__PAYMENT_URL": mocks + "/payments",
            "SERVER_LLM__MOCK_URL": mocks + "/foundry",
            "GATEWAY_SECURITY__CAS_URL": mocks + "/cas", "GATEWAY_SECURITY__OPA_URL": mocks + "/opa",
            "GATEWAY_PROXY__SERVER_URL": url,
        }.items():
            monkeypatch.setenv(name, value)
        for link in ("HOST_MOCKS", "GATEWAY_MOCKS", "HOST_GATEWAY", "SERVER_MOCKS", "GATEWAY_SERVER"):
            monkeypatch.setenv(f"FRAUD_{link}_TOKEN", token_urlsafe())
        for name, value in (overrides or {}).items():
            monkeypatch.setenv(name, value)

        async with httpx.AsyncClient(trust_env=False) as http:
            stack = Customers(http, mocks, audience, passwords, bank_entries)
            services = create_mocks(ledger=stack.ledger)
            services.middleware("http")(stack.observe)
            async with serve(services, backend), serve(create_gateway(), gateway):
                yield stack, server


@pytest_asyncio.fixture
async def chat(customers, monkeypatch):
    async with chat_session(customers, monkeypatch) as session:
        yield session


@asynccontextmanager
async def chat_session(customers, monkeypatch, config=None):
    from mcp_host.main import create_app

    origin = "http://127.0.0.1:8000"
    for key in tuple(os.environ):
        if key.startswith("HOST_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("HOST_SECURITY__CAS_URL", customers.mocks + "/cas")
    monkeypatch.setenv("HOST_MCP__GATEWAY_URL", customers.gateway)
    monkeypatch.setenv("HOST_LLM__MOCK_URL", customers.mocks + "/foundry")
    if config:
        monkeypatch.setenv("HOST_CONFIG_DIR", str(config))
    app = create_app()

    @asynccontextmanager
    async def session(username="cliente-a"):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=origin, headers={"Origin": origin},
        ) as client:
            login = await client.post("/api/session", json={
                "username": username, "password": customers.passwords[username],
            })
            login.raise_for_status()
            client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
            yield client

    async with app.router.lifespan_context(app):
        yield session
