"""Run the copied server in a fresh interpreter. Only CAS is simulated."""
import os
import socket
import sys
from pathlib import Path

import httpx
import uvicorn

sys.path.insert(0, str(Path.cwd() / "src"))
from mcp_server.server import create_app


def introspect(request: httpx.Request) -> httpx.Response:
    assert request.method == "POST" and request.url.path == "/cas/introspect"
    assert request.headers["x-service-authorization"] == os.environ["MCP_SERVER_CAS_TOKEN"]
    return httpx.Response(200, json={
        "active": True, "sub": "user", "sid": "session", "attention_id": "context",
    })


app = create_app(transport=None if os.environ["TEST_REAL_CAS"] == "1" else httpx.MockTransport(introspect))
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    Path("port").write_text(str(sock.getsockname()[1]), encoding="ascii")
    uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[sock])
