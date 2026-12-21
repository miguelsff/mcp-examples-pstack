import os
import re
import sys
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "mcp-gateway/tests/integration"))
from isolated_stack import LOOPBACK, _reserve_port, _start, isolated_stack

SESSION = "/api/session"
MESSAGES = "/api/chat/messages"


@contextmanager
def host_stack(*, customers, scenarios=None, gateway_body_limit=None):
    with isolated_stack(customers=customers, scenarios=scenarios, gateway_body_limit=gateway_body_limit) as (
        mocks, gateway, keys,
    ), ExitStack() as stack:
        directory = Path(stack.enter_context(TemporaryDirectory(prefix="host-test-")))
        reservation = stack.enter_context(closing(_reserve_port()))
        port = str(reservation.getsockname()[1])
        env = {
            key: value for key, value in os.environ.items()
            if key.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE",
                               "LOCALAPPDATA", "APPDATA", "COMSPEC", "PATHEXT"}
        }
        env.update(
            PYTHONPATH="src", PYTHONUTF8="1", APP_PROFILE="test", HOST_HTTP__PORT=port,
            HOST_SECURITY__CAS_URL=mocks + "/cas", HOST_MCP__GATEWAY_URL=gateway,
            HOST_LLM__MOCK_URL=mocks + "/foundry",
            FRAUD_HOST_MOCKS_TOKEN=keys["HOST_MOCKS"], FRAUD_HOST_GATEWAY_TOKEN=keys["HOST_GATEWAY"],
            FASTMCP_CHECK_FOR_UPDATES="off", OTEL_SDK_DISABLED="true", NO_PROXY="*",
        )
        args = ["-m", "mcp_host.main"]
        _start(stack, directory, "mcp-host", args, reservation, env)
        yield f"http://{LOOPBACK}:{port}"


def checked(response, expected=200):
    assert response.status_code == expected, (response.request.url.path, response.status_code)
    assert "no-store" in response.headers["cache-control"]
    assert not any(key in response.text for key in (
        "access_token", "consent_ref", "Bearer ", "X-Service-Authorization",
    ))
    assert not re.search(r"eyJ[\w-]+\.[\w-]+\.[\w-]+", response.text)
    return response.json()


def public(response):
    data = checked(response)
    assert data["conversation_id"] and data["message"]
    assert set(data) <= {"conversation_id", "message", "proposal_id", "result"}
    assert all(name not in response.text for name in (
        "verification_id", "attention_id", "VER-", "MOV-", "csrf_token",
    ))
    return data
