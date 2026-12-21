import os
from shutil import copyfile

import httpx
import pytest
import yaml
from pydantic import HttpUrl, ValidationError

from mcp_host import Settings, load_settings
from mcp_host import settings as settings_module
from mcp_host.features.duplicate_charge.agent import Stage, build_agent


@pytest.fixture(autouse=True)
def clean_process_env(monkeypatch):
    for key in tuple(os.environ):
        if key.upper() == "APP_PROFILE" or key.upper().startswith("HOST_"):
            monkeypatch.delenv(key)


@pytest.fixture
def local_yaml(monkeypatch, tmp_path):
    for name in ("application.yaml", "application-local.yaml"):
        copyfile(settings_module._CONFIG_DIR / name, tmp_path / name)
    monkeypatch.setattr(settings_module, "_CONFIG_DIR", tmp_path)
    return tmp_path


@pytest.fixture
def prod_env(monkeypatch):
    monkeypatch.setenv("APP_PROFILE", "prod")
    values = {
        "HOST_HTTP__HOST": "0.0.0.0",
        "HOST_SECURITY__ALLOWED_HOSTS": '["fraud.example.test","model.example.test"]',
        "HOST_MCP__GATEWAY_URL": "https://fraud.example.test/tools",
        "HOST_SECURITY__CAS_URL": "https://fraud.example.test/cas",
        "HOST_LLM__FOUNDRY__ENDPOINT": "https://model.example.test",
        "HOST_LLM__FOUNDRY__DEPLOYMENT": "sample-deployment",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)


def test_default_profile_uses_own_yaml_and_ignores_dotenv(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("APP_PROFILE=prod\nHOST_HTTP__PORT=9000\n", encoding="utf-8")

    settings = load_settings()

    assert Settings is settings_module.Settings
    assert type(settings) is Settings
    assert settings.profile == "local"
    assert settings.http.host == "127.0.0.1"
    assert settings.http.port == 8000
    assert settings.mcp.timeout_seconds == 15.0
    assert settings.llm.provider == "mock"
    assert settings.llm.temperature == 0.2
    assert settings.llm.ollama is not None and settings.llm.ollama.model == "llama3.2"
    assert settings.llm.openai is not None and settings.llm.openai.model == "gpt-5.4-mini"
    assert settings.security.allowed_hosts == ()


def test_simulation_needs_no_other_provider_options(local_yaml):
    base = local_yaml / "application.yaml"
    data = yaml.safe_load(base.read_text(encoding="utf-8"))
    data.pop("llm", None)
    base.write_text(yaml.safe_dump(data), encoding="utf-8")
    profile = local_yaml / "application-local.yaml"
    data = yaml.safe_load(profile.read_text(encoding="utf-8"))
    data["llm"] = {"provider": "mock", "mock_url": "http://localhost:8300/foundry"}
    profile.write_text(yaml.safe_dump(data), encoding="utf-8")

    assert load_settings().llm.provider == "mock"


def test_test_profile_is_isolated(monkeypatch):
    monkeypatch.setenv("APP_PROFILE", "test")
    settings = load_settings()

    assert settings.profile == "test"
    assert settings.http.host == "127.0.0.1"
    assert settings.security.cas_url.host == "127.0.0.1"
    assert settings.llm.provider == "mock"
    assert settings.llm.temperature == 0.0
    assert settings.llm.ollama is None


def test_prefixed_environment_merges_typed_overrides(monkeypatch):
    monkeypatch.setenv("SERVER_HTTP__PORT", "invalid")
    monkeypatch.setenv("SERVER_LLM__PROVIDER", "invalid")
    monkeypatch.setenv("HOST_HTTP__PORT", "9500")
    monkeypatch.setenv("HOST_MCP__GATEWAY_URL", "http://[::1]:9501/tools")

    settings = load_settings()

    assert settings.http.port == 9500
    assert settings.http.host == "127.0.0.1"
    assert settings.mcp.gateway_url == HttpUrl("http://[::1]:9501/tools")
    monkeypatch.setenv("HOST_HTTP__PORT", "9502")
    assert load_settings().http.port == 9502
    assert settings.http.port == 9500


def test_settings_precedence_and_list_replacement(monkeypatch, local_yaml):
    base = local_yaml / "application.yaml"
    profile = local_yaml / "application-local.yaml"
    profile_data = yaml.safe_load(profile.read_text(encoding="utf-8"))
    assert load_settings().logging.level == "INFO"

    with base.open("a", encoding="utf-8") as stream:
        stream.write("logging:\n  level: ERROR\nsecurity:\n  allowed_hosts: [base.example]\n")
    assert load_settings().logging.level == "ERROR"

    profile_data["security"]["allowed_hosts"] = ["profile.example", "other.example"]
    profile_data["logging"] = {"level": "WARNING"}
    profile.write_text(yaml.safe_dump(profile_data), encoding="utf-8")
    from_profile = load_settings()
    assert from_profile.logging.level == "WARNING"
    assert from_profile.security.allowed_hosts == ("profile.example", "other.example")

    monkeypatch.setenv("HOST_LOGGING__LEVEL", "DEBUG")
    monkeypatch.setenv("HOST_SECURITY__ALLOWED_HOSTS", '["process.example"]')
    from_env = load_settings()
    assert from_env.logging.level == "DEBUG"
    assert from_env.security.allowed_hosts == ("process.example",)


@pytest.mark.parametrize("profile", ("", "LOCAL", " test", "../prod", "staging", "connected"))
def test_unknown_profile_fails_before_file_lookup(monkeypatch, profile):
    monkeypatch.setenv("APP_PROFILE", profile)
    monkeypatch.setattr(settings_module, "_CONFIG_DIR", None)

    with pytest.raises(ValueError, match="APP_PROFILE"):
        load_settings()


def test_unknown_yaml_key_fails(local_yaml):
    with (local_yaml / "application-local.yaml").open("a", encoding="utf-8") as stream:
        stream.write("\nunknown_key: true\n")

    with pytest.raises(ValidationError, match="unknown_key"):
        load_settings()


@pytest.mark.parametrize("profile", ("local", "test"))
@pytest.mark.parametrize(
    ("name", "value", "field"),
    (
        ("HOST_HTTP__HOST", "0.0.0.0", "http.host"),
        ("HOST_MCP__GATEWAY_URL", "https://fraud.example.test/tools", "mcp.gateway_url"),
    ),
)
def test_non_model_services_stay_on_loopback(monkeypatch, profile, name, value, field):
    monkeypatch.setenv("APP_PROFILE", profile)
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError, match=field):
        load_settings()


@pytest.mark.parametrize("provider", ("ollama", "foundry", "openai"))
def test_test_profile_only_allows_simulation(monkeypatch, provider):
    monkeypatch.setenv("APP_PROFILE", "test")
    monkeypatch.setenv("HOST_LLM__PROVIDER", provider)
    monkeypatch.setenv("HOST_LLM__FOUNDRY__ENDPOINT", "http://127.0.0.1:8400")
    monkeypatch.setenv("HOST_LLM__FOUNDRY__DEPLOYMENT", "model")

    with pytest.raises(ValidationError, match="llm.provider is incompatible"):
        load_settings()


def test_local_foundry_requires_endpoint_and_deployment(monkeypatch):
    monkeypatch.setenv("HOST_LLM__PROVIDER", "foundry")
    with pytest.raises(ValidationError, match="llm.provider=foundry requires llm.foundry.endpoint and deployment"):
        load_settings()


def test_prod_rejects_a_loopback_model_even_if_allowlisted(prod_env, monkeypatch):
    monkeypatch.setenv("HOST_SECURITY__ALLOWED_HOSTS", '["fraud.example.test", "localhost"]')
    monkeypatch.setenv("HOST_LLM__FOUNDRY__ENDPOINT", "https://localhost")
    with pytest.raises(ValidationError, match="llm.foundry.endpoint.*loopback"):
        load_settings()


def test_local_foundry_accepts_an_allowlisted_external_destination(local_yaml):
    path = local_yaml / "application-local.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["llm"].update(provider="foundry", foundry={
        "endpoint": "https://model.example.test", "deployment": "sample",
    })
    data["security"]["allowed_hosts"] = ["model.example.test"]
    path.write_text(yaml.safe_dump(data), encoding="utf-8")

    settings = load_settings()
    assert settings.profile == "local"
    assert settings.llm.provider == "foundry"
    assert settings.llm.foundry is not None and settings.llm.foundry.endpoint.host == "model.example.test"


def test_incomplete_prod_fails(monkeypatch):
    monkeypatch.setenv("APP_PROFILE", "prod")

    with pytest.raises(ValidationError, match="http.host"):
        load_settings()


def test_complete_prod_uses_authorized_configured_endpoints(prod_env):
    settings = load_settings()

    assert settings.profile == "prod"
    assert settings.http.host == "0.0.0.0"
    assert str(settings.mcp.gateway_url) == "https://fraud.example.test/tools"
    assert settings.llm.provider == "foundry"
    assert settings.llm.foundry is not None and settings.llm.foundry.deployment == "sample-deployment"
    assert settings.llm.ollama is None


@pytest.mark.asyncio
@pytest.mark.parametrize("base", ["", "/openai/v1/"])
async def test_prod_model_requires_its_own_external_access(prod_env, monkeypatch, base):
    monkeypatch.setenv("HOST_LLM__FOUNDRY__ENDPOINT", "https://model.example.test" + base)
    settings = load_settings()
    key = "HOST_FOUNDRY_ACCESS_TOKEN"
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": '{"action":"get_transactions"}'},
        }]})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(respond),
        headers={"Authorization": "Bearer user", "X-Service-Authorization": "private"},
        cookies={"session": "private"}, auth=("user", "private"),
    ) as http:
        for invalid in ("", "bad\r\nvalue"):
            monkeypatch.setenv(key, invalid)
            with pytest.raises(ValueError, match=key) as error:
                build_agent(settings.llm, http)
            assert "bad" not in str(error.value)
        assert not calls
        monkeypatch.setenv(key, "test-only-host")
        agent = build_agent(settings.llm, http)
        assert "test-only" not in repr(agent)
        assert await agent.propose(Stage.START) == "get_transactions"

    request, = calls
    assert str(request.url) == "https://model.example.test/openai/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer test-only-host"
    assert not {"cookie", "x-service-authorization"} & request.headers.keys()
    assert b"test-only" not in request.content and b"private" not in request.content


@pytest.mark.parametrize(
    ("name", "value", "message"),
    (
        ("HOST_MCP__GATEWAY_URL", "http://fraud.example.test/tools", "must use HTTPS"),
        ("HOST_MCP__GATEWAY_URL", "https://fraud.example.test.other.test/tools", "host listed"),
        ("HOST_SECURITY__ALLOWED_HOSTS", "[]", "allowed_hosts is required"),
        ("HOST_LLM__PROVIDER", "openai", "llm.provider is incompatible"),
        ("HOST_LLM__FOUNDRY__DEPLOYMENT", "", "llm.foundry.deployment"),
        ("HOST_LLM__FOUNDRY__ENDPOINT", "https://model.example.test/models", "llm.foundry.endpoint"),
        ("HOST_LLM__FOUNDRY__ENDPOINT", "https://unlisted.example.test", "host listed"),
    ),
)
def test_prod_rejects_invalid_configuration(prod_env, monkeypatch, name, value, message):
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError, match=message):
        load_settings()


def test_endpoint_credential_is_rejected_without_exposing_it(monkeypatch):
    secret = "sensitive-demo-value"
    monkeypatch.setenv("HOST_SECURITY__CAS_URL", f"http://user:{secret}@127.0.0.1:8300/cas")

    with pytest.raises(ValidationError, match="must omit credentials") as error:
        load_settings()

    assert secret not in str(error.value)


@pytest.mark.parametrize("section, field", [
    ("http", "port"), ("llm", "temperature"), ("mcp", "timeout_seconds"),
])
def test_reject_boolean_in_number(local_yaml, section, field):
    profile = local_yaml / "application-local.yaml"
    data = yaml.safe_load(profile.read_text(encoding="utf-8"))
    data[section][field] = True
    profile.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValidationError, match=field):
        load_settings()
