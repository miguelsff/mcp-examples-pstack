import math
import os
import sys
from pathlib import Path
from time import perf_counter

from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
APPS = ("host", "gateway", "server")


def check_profiles(loaders):
    os.environ["APP_PROFILE"] = "local"
    host, gateway, server = (load() for load in loaders)
    assert host.llm.provider == "mock"
    assert server.llm.provider == "mock"
    assert server.llm.mock_url == host.llm.mock_url
    assert str(host.mcp.gateway_url) == f"http://{gateway.http.host}:{gateway.http.port}{gateway.http.path}"
    assert str(gateway.proxy.server_url) == f"http://{server.http.host}:{server.http.port}{server.http.path}"
    assert host.security.cas_url == gateway.security.cas_url == server.security.cas_url

    os.environ["SERVER_LLM__PROVIDER"] = "ollama"
    assert loaders[0]() == host and loaders[1]() == gateway
    assert loaders[2]().llm.provider == "ollama"
    del os.environ["SERVER_LLM__PROVIDER"]

    os.environ["APP_PROFILE"] = "test"
    test_host, test_gateway, test_server = (load() for load in loaders)
    assert test_host.llm.provider == test_server.llm.provider == "mock"
    assert test_host.llm.mock_url == test_server.llm.mock_url
    assert test_gateway.profile == "test"

    os.environ["APP_PROFILE"] = "prod"
    for load in loaders:
        try:
            load()
        except ValidationError as exc:
            if not any(error["loc"] == ("http", "host") for error in exc.errors()):
                raise
        else:
            raise AssertionError(f"{load.__module__} accepted incomplete prod configuration")
    print("OK: local, test, server override, isolated Host/Gateway, incomplete prod rejected")


def benchmark(loaders):
    os.environ.update(APP_PROFILE="local", HOST_LLM__PROVIDER="mock", SERVER_LLM__PROVIDER="mock")
    times = []
    for index in range(35):
        start = perf_counter()
        configs = [load() for load in loaders]
        elapsed_ms = 1000 * (perf_counter() - start)
        assert [cfg.http.port for cfg in configs] == [8000, 8100, 8200]
        if index >= 5:
            times.append(elapsed_ms)
    p95 = sorted(times)[math.ceil(0.95 * len(times)) - 1]
    print("samples_ms:", " ".join(f"{ms:.3f}" for ms in times))
    print(f"n={len(times)} p95={p95:.3f} ms range={min(times):.3f}..{max(times):.3f} ms")
    if p95 > 150:
        raise SystemExit("p95 exceeds 150 ms")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so profile assertions are checked")
    for key in tuple(os.environ):
        if key.upper().startswith(("HOST_", "GATEWAY_", "SERVER_")):
            del os.environ[key]
    for app in APPS:
        sys.path.insert(0, str(ROOT / f"mcp-{app}" / "src"))

    import mcp_gateway
    import mcp_host
    import mcp_server

    readers = (mcp_host.load_settings, mcp_gateway.load_settings, mcp_server.load_settings)
    check_profiles(readers)
    benchmark(readers)
