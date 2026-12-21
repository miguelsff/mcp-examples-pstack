import os
import secrets
import socket
import subprocess
import tempfile
import time
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


ROOT = Path(__file__).resolve().parents[3]
LOOPBACK = "127.0.0.1"


def _write_test_keys(directory):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_path = directory / "cas-private.pem"
    public_path = directory / "cas-public.pem"
    private_path.write_bytes(
        private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    public_path.write_bytes(
        private.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    return str(private_path), str(public_path)


def _reserve_port():
    sock = socket.socket()
    sock.bind((LOOPBACK, 0))
    return sock


def _stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def _release_log(path):
    # Windows puede conservar abierto el registro un instante tras finalizar el intérprete.
    deadline = time.monotonic() + 2
    while True:
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


def _start(stack, directory, app, args, reservation, env):
    cwd = ROOT / app
    python = cwd / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        raise RuntimeError(f"Prepare {app} with uv sync --locked first")
    log_path = directory / f"{app}.log"
    stack.callback(_release_log, log_path)
    log = stack.enter_context(log_path.open("wb"))
    port = reservation.getsockname()[1]
    reservation.close()
    proc = subprocess.Popen(
        [str(python), *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=log,
        stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    stack.callback(_stop, proc)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"{app} stopped before startup (exit {proc.returncode})")
        with socket.socket() as probe:
            probe.settimeout(0.15)
            if probe.connect_ex((LOOPBACK, port)) == 0:
                print(f"Ready: {app} on {LOOPBACK}:{port}", flush=True)
                return
        time.sleep(0.1)
    raise TimeoutError(f"{app} did not start within 30 seconds")


@contextmanager
def isolated_stack(*, opa_outage=False, customers=None, scenarios=None):
    with tempfile.TemporaryDirectory(prefix="mcp-test-") as tmp, ExitStack() as stack:
        directory = Path(tmp)
        private_key, public_key = _write_test_keys(directory)
        sockets = [stack.enter_context(closing(_reserve_port())) for _ in range(3)]
        mock_port, server_port, gateway_port = [str(sock.getsockname()[1]) for sock in sockets]
        mocks = f"http://{LOOPBACK}:{mock_port}"
        server = f"http://{LOOPBACK}:{server_port}/mcp"
        gateway = f"http://{LOOPBACK}:{gateway_port}/tools"

        tokens = {
            link: secrets.token_urlsafe(32)
            for link in ("HOST_MOCKS", "GATEWAY_MOCKS", "SERVER_MOCKS",
                         "HOST_GATEWAY", "GATEWAY_SERVER")
        }
        password = secrets.token_urlsafe(24)
        base = {
            key: value for key, value in os.environ.items()
            if key.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE",
                               "LOCALAPPDATA", "APPDATA", "COMSPEC", "PATHEXT"}
        }
        base.update(
            APP_PROFILE="test", PYTHONPATH="src", PYTHONUTF8="1", NO_PROXY="*",
            FRAUD_MCP_AUDIENCE=gateway, FASTMCP_ENABLE_RICH_LOGGING="false",
            FASTMCP_CHECK_FOR_UPDATES="off", OTEL_SDK_DISABLED="true",
        )

        def environment(*links, **values):
            credentials = {f"FRAUD_{link}_TOKEN": tokens[link] for link in links}
            return base | credentials | values

        credentials = (
            {"FRAUD_ADVISOR_PASSWORD": password} if customers is None else
            {"FRAUD_CUSTOMER_A_PASSWORD": customers[0], "FRAUD_CUSTOMER_B_PASSWORD": customers[1]}
        )
        entrypoint = "mcp_server.server"
        server_options = {}
        gateway_options = {}
        if customers is None:
            tests = ROOT / "tests"
            credentials["OPA_POLICY_FILE"] = str(tests / "advisor/access.yaml")
            gateway_options["GATEWAY_SECURITY__PUBLICATION_FILE"] = str(tests / "advisor/publication.yaml")
            entrypoint = "advisor.server"
            server_options = {
                "PYTHONPATH": os.pathsep.join(("src", str(tests))), "TEST_MESSAGES_URL": mocks + "/messages",
            }
        if scenarios is not None:
            credentials["FRAUD_SCENARIOS_FILE"] = str(scenarios)
        _start(stack, directory, "mocks", ["main.py"], sockets[0], environment(
            "HOST_MOCKS", "GATEWAY_MOCKS", "SERVER_MOCKS",
            FRAUD_MOCKS_PORT=mock_port, FRAUD_PRIVATE_KEY_FILE=private_key,
            **credentials,
        ))
        _start(stack, directory, "mcp-server", ["-m", entrypoint], sockets[1], environment(
            "GATEWAY_SERVER", "SERVER_MOCKS", FRAUD_PUBLIC_KEY_FILE=public_key,
            SERVER_HTTP__PORT=server_port, SERVER_SECURITY__CAS_URL=mocks + "/cas",
            SERVER_CLIENTS__BANK_URL=mocks + "/bank", SERVER_CLIENTS__PAYMENT_URL=mocks + "/payments",
            **server_options,
            SERVER_LLM__MOCK_URL=mocks + "/foundry",
        ))
        opa = mocks + "/opa"
        if opa_outage:
            unavailable = stack.enter_context(closing(_reserve_port()))
            opa = f"http://{LOOPBACK}:{unavailable.getsockname()[1]}/opa"
        _start(stack, directory, "mcp-gateway", ["-m", "mcp_gateway.main"], sockets[2], environment(
            "HOST_GATEWAY", "GATEWAY_SERVER", "GATEWAY_MOCKS", FRAUD_PUBLIC_KEY_FILE=public_key,
            GATEWAY_HTTP__PORT=gateway_port, GATEWAY_SECURITY__CAS_URL=mocks + "/cas",
            GATEWAY_SECURITY__OPA_URL=opa, GATEWAY_PROXY__SERVER_URL=server, **gateway_options,
        ))
        yield mocks, server, gateway, tokens, password
