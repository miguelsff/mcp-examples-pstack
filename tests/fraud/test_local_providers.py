"""Ensayo sin DNS ni sockets del cambio de YAML hacia un recurso HTTPS autorizado."""
import json
import os
from shutil import copyfile

import httpx
import pytest
import yaml

from customer_stack import ROOT
from mcp_host.features.duplicate_charge.agent import Stage, build_agent
from mcp_host.settings import load_settings as host_settings
from mcp_host.shared.errors import Failure as HostFailure
from mcp_server.registry import build_catalog
from mcp_server.settings import load_settings as server_settings
from mcp_server.shared.errors import Failure as ServerFailure
from mcp_server.shared.llm.client import choose
from mcp_server.shared.llm.factory import select_provider
from mcp_server.shared.tracing import Trace


@pytest.fixture
def local_configs(tmp_path, monkeypatch):
    for key in tuple(os.environ):
        if key.startswith(("HOST_", "SERVER_")):
            monkeypatch.delenv(key)
    monkeypatch.setenv("APP_PROFILE", "local")
    for component in ("host", "server"):
        folder = tmp_path / component
        folder.mkdir()
        for name in ("application.yaml", "application-local.yaml"):
            copyfile(ROOT / f"mcp-{component}/config" / name, folder / name)
        prefix = component.upper()
        monkeypatch.setenv(f"{prefix}_CONFIG_DIR", str(folder))
        monkeypatch.setenv(f"{prefix}_FOUNDRY_ACCESS_TOKEN", f"test-only-{component}")
    return tmp_path


def configure_foundry(folder, endpoint="https://model.example.test"):
    path = folder / "application-local.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["security"]["allowed_hosts"] = ["model.example.test"]
    data["llm"].update(provider="foundry", foundry={
        "endpoint": endpoint, "deployment": folder.name,
    })
    path.write_text(yaml.safe_dump(data), encoding="utf-8")


@pytest.mark.parametrize("component,load", [("host", host_settings), ("server", server_settings)])
@pytest.mark.parametrize("key,value,reason", [
    ("SECURITY__ALLOWED_HOSTS", "[]", "security.allowed_hosts"),
    ("LLM__FOUNDRY__ENDPOINT", "http://model.example.test", "HTTPS"),
    ("LLM__FOUNDRY__ENDPOINT", "https://other.example.test", "security.allowed_hosts"),
    ("LLM__OLLAMA__BASE_URL", "https://model.example.test", "llm.ollama.base_url.*loopback"),
    ("LLM__MOCK_URL", "https://model.example.test", "llm.mock_url.*loopback"),
    ("SECURITY__CAS_URL", "https://model.example.test", "security.cas_url.*loopback"),
])
def test_local_only_allows_authorized_model_traffic(local_configs, monkeypatch, component, load, key, value, reason):
    configure_foundry(local_configs / component)
    monkeypatch.setenv(f"{component.upper()}_{key}", value)
    with pytest.raises(ValueError, match=reason):
        load()


def test_bad_server_destination_identifies_the_affected_tool(local_configs, monkeypatch):
    configure_foundry(local_configs / "server")
    monkeypatch.setenv("SERVER_LLM__FOUNDRY__ENDPOINT", "https://model.example.test/wrong")
    with pytest.raises(ValueError, match="summarize_case.*llm.foundry.endpoint.*Azure"):
        server_settings()


@pytest.mark.asyncio
async def test_each_consumer_stops_at_startup_without_its_own_credential(local_configs, monkeypatch):
    configure_foundry(local_configs / "server")
    configure_foundry(local_configs / "host")
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: pytest.fail("Network call"))) as http:
        monkeypatch.delenv("SERVER_FOUNDRY_ACCESS_TOKEN")
        with pytest.raises(ValueError, match="summarize_case.*SERVER_FOUNDRY_ACCESS_TOKEN"):
            build_catalog(server_settings(), http)
        monkeypatch.setenv("SERVER_FOUNDRY_ACCESS_TOKEN", "test-only-server")
        monkeypatch.delenv("HOST_FOUNDRY_ACCESS_TOKEN")
        with pytest.raises(ValueError, match="HOST_FOUNDRY_ACCESS_TOKEN"):
            build_agent(host_settings().llm, http)


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["https://model.example.test", "http://127.0.0.1:8400"])
async def test_only_yaml_switches_each_component_to_the_authorized_service(local_configs, endpoint):
    calls = []

    def respond(request):
        calls.append(request.url.path)
        if request.url.path.startswith("/foundry/"):
            assert request.url.host == "127.0.0.1"
            assert "authorization" not in request.headers
            if request.method == "GET":
                return httpx.Response(200, json={"scenarios": [{
                    "name": "demo", "messages": ["Inicio"], "tools": [{"name": "get_transactions"}],
                }]})
            return httpx.Response(200, json={"summary": "Opción A"})
        assert str(request.url) == endpoint + "/openai/v1/chat/completions"
        model = json.loads(request.content)["model"]
        if request.url.host == "127.0.0.1":
            assert "authorization" not in request.headers
        else:
            assert request.headers["Authorization"] == f"Bearer test-only-{model}"
        content = '{"action":"get_transactions"}' if model == "host" else "Opción B"
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop", "message": {"role": "assistant", "content": content},
        }]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond), trust_env=False) as http:
        initial_host, initial_server = host_settings(), server_settings()
        scenarios = await build_agent(initial_host.llm, http).scenarios()
        assert scenarios is not None and scenarios.messages == ["Inicio"]
        choices = ("Opción A", "Opción B")
        first = select_provider(initial_server.llm, http, "prompt")
        assert await first.summarize(choices, request_id="first") == "Opción A"

        configure_foundry(local_configs / "server", endpoint)
        assert host_settings() == initial_host
        second = select_provider(server_settings().llm, http, "prompt")
        assert await second.summarize(choices, request_id="second") == "Opción B"

        configure_foundry(local_configs / "host", endpoint)
        agent = build_agent(host_settings().llm, http)
        assert await agent.scenarios() is None
        assert await agent.propose(Stage.START) == "get_transactions"
    assert calls == [
        "/foundry/scenarios", "/foundry/summary",
        "/openai/v1/chat/completions", "/openai/v1/chat/completions",
    ]


def configure_openai(folder):
    path = folder / "application-local.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["security"]["allowed_hosts"] = ["api.openai.com"]
    data["llm"]["provider"] = "openai"
    data["llm"]["openai"]["model"] = f"test-{folder.name}"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")


@pytest.mark.asyncio
async def test_openai_chat_sends_only_read_choices_and_uses_its_own_key(local_configs, monkeypatch):
    configure_openai(local_configs / "host")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-chat")

    def respond(request):
        assert request.method == "POST" and str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-only-chat"
        assert not {"cookie", "x-service-authorization"} & set(request.headers)
        body = json.loads(request.content)
        assert body["model"] == "test-host"
        assert body["response_format"] == {"type": "json_object"}
        prompt, options = body["messages"]
        assert "JSON" in prompt["content"]
        assert json.loads(options["content"]) == {"stage": "START", "choices": ["get_transactions"]}
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": '{"action":"get_transactions"}'},
        }]})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(respond), cookies={"session": "local"}, auth=("a", "b"),
    ) as http:
        agent = build_agent(host_settings().llm, http)
        assert await agent.scenarios() is None
        assert await agent.propose(Stage.START) == "get_transactions"
        assert "test-only-chat" not in repr(agent)
    assert server_settings().llm.provider == "mock"


@pytest.fixture
def openai(local_configs, monkeypatch):
    for component in ("host", "server"):
        configure_openai(local_configs / component)
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-openai")


@pytest.mark.parametrize("prefix,load", [("HOST", host_settings), ("SERVER", server_settings)])
def test_openai_only_accepts_the_official_allowed_destination(openai, monkeypatch, prefix, load):
    monkeypatch.setenv(f"{prefix}_SECURITY__ALLOWED_HOSTS", '["other.example.test"]')
    with pytest.raises(ValueError, match="security.allowed_hosts"):
        load()
    monkeypatch.setenv(f"{prefix}_LLM__OPENAI__ENDPOINT", "https://other.example.test")
    with pytest.raises(ValueError, match="extra_forbidden|Extra inputs"):
        load()


@pytest.mark.asyncio
async def test_openai_rejects_missing_key_instead_of_using_foundry_token(openai, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY")
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: pytest.fail("Network call"))) as http:
        with pytest.raises(ValueError, match="OPENAI_API_KEY"):
            build_agent(host_settings().llm, http)
        with pytest.raises(ValueError, match="summarize_case.*OPENAI_API_KEY"):
            build_catalog(server_settings(), http)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 307])
async def test_openai_rejection_never_retries_redirects_or_uses_another_provider(openai, status):
    calls = []

    def reject(request):
        calls.append(str(request.url))
        return httpx.Response(status, headers={"location": "https://other.example.test"}, text="private")

    async with httpx.AsyncClient(transport=httpx.MockTransport(reject), follow_redirects=True) as http:
        with pytest.raises(HostFailure, match="^upstream_unavailable$"):
            await build_agent(host_settings().llm, http).propose(Stage.START)
        model = select_provider(server_settings().llm, http, "prompt")
        assert "test-only-openai" not in repr(model)
        with pytest.raises(ServerFailure, match="^upstream_unavailable$"):
            await choose(model, ("Opción activa",), Trace())
    assert calls == ["https://api.openai.com/v1/chat/completions"] * 2
