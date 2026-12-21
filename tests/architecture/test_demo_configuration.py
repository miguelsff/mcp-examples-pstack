import os
import sys
import tomllib
from shutil import copyfile

import pytest
import yaml

from dev import demo_config

CAS_KEYS = str(demo_config.FIXTURES / "cas-private.pem"), str(demo_config.FIXTURES / "cas-public.pem")

sys.path.insert(0, str(demo_config.ROOT / "mcp-host/src"))

from mcp_host.settings import load_settings as load_host
from mcp_server import registry
from mcp_server.settings import load_settings as load_server


@pytest.mark.parametrize("component", ["mcp-server", "mcp-host", "mcp-gateway", "mocks"])
def test_python_pin_matches_lockfile(component):
    project = demo_config.ROOT / component
    pin = project / ".python-version"
    assert pin.is_file(), f"Falta {component}/.python-version"
    version = pin.read_text(encoding="utf-8").strip()
    assert version == "3.12"
    lockfile = tomllib.loads((project / "uv.lock").read_text(encoding="utf-8"))
    assert lockfile["requires-python"] == f"=={version}.*"


@pytest.fixture
def local_yaml(tmp_path, monkeypatch):
    for target in ("host", "server"):
        folder = tmp_path / target
        folder.mkdir()
        for name in ("application.yaml", "application-local.yaml"):
            copyfile(demo_config.ROOT / f"mcp-{target}/config" / name, folder / name)
        prefix = target.upper()
        monkeypatch.setenv(f"{prefix}_CONFIG_DIR", str(folder))
        monkeypatch.setenv(f"{prefix}_OPENAI_API_KEY", f"key-{target}")
        monkeypatch.setenv(f"{prefix}_FOUNDRY_ACCESS_TOKEN", f"token-{target}")

    def select(target, provider, *, endpoint="https://model.example.test", allowed=None):
        path = tmp_path / target / "application-local.yaml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data["llm"]["provider"] = provider
        if provider == "openai":
            data["llm"]["openai"]["model"] = f"test-{target}"
            data["security"]["allowed_hosts"] = ["api.openai.com"]
        if provider == "foundry":
            data["llm"]["foundry"] = {"endpoint": endpoint, "deployment": target}
            data["security"]["allowed_hosts"] = ["model.example.test"]
        if allowed is not None:
            data["security"]["allowed_hosts"] = allowed
        path.write_text(yaml.safe_dump(data), encoding="utf-8")

    return select


@pytest.mark.parametrize("component", ["mcp-host", "mcp-server"])
def test_demo_has_no_connected_profile(component):
    retired = demo_config.ROOT / component / "config/application-connected.yaml"
    assert not retired.exists(), f"Configura el proveedor de {component} en application-local.yaml."


def test_demo_credentials_are_fixed_and_scoped(tmp_path, monkeypatch, local_yaml):
    monkeypatch.chdir(tmp_path)
    for component in ("host", "server"):
        local_yaml(component, "mock")
    first = demo_config.configure(keys=CAS_KEYS)
    restarted = demo_config.configure(keys=CAS_KEYS)
    debug = demo_config.configure(keys=CAS_KEYS, server_in_ide=True)
    customer_passwords = ("FRAUD_CUSTOMER_A_PASSWORD", "FRAUD_CUSTOMER_B_PASSWORD")

    assert all(first["mocks"][key] == restarted["mocks"][key] for key in customer_passwords), (
        "Las contraseñas ficticias cambian entre arranques"
    )
    assert first["mocks"][customer_passwords[0]] != first["mocks"][customer_passwords[1]]
    assert all(not set(customer_passwords) & env.keys() for name, env in first.items() if name != "mocks")
    links = {
        "FRAUD_HOST_MOCKS_TOKEN": ("mcp-host", "mocks"),
        "FRAUD_SERVER_MOCKS_TOKEN": ("mcp-server", "mocks"),
        "FRAUD_GATEWAY_MOCKS_TOKEN": ("mcp-gateway", "mocks"),
        "FRAUD_HOST_GATEWAY_TOKEN": ("mcp-host", "mcp-gateway"),
        "FRAUD_GATEWAY_SERVER_TOKEN": ("mcp-gateway", "mcp-server"),
    }
    assert len({first[source][key] for key, (source, _) in links.items()}) == len(links)
    for environments in (first, restarted, debug):
        assert {key for env in environments.values() for key in env if key.endswith("_TOKEN")} == links.keys()
        for key, (source, target) in links.items():
            recipients = {name: env[key] for name, env in environments.items() if key in env}
            assert recipients.keys() == {source, target}
            assert all(value == first[source][key] for value in recipients.values()), (
                f"{key} cambia entre arranques o modos de la demo"
            )
    assert not (tmp_path / "clientes.json").exists()


@pytest.mark.parametrize("host, server, expected", [
    ("mock", "mock", {}),
    ("ollama", "mock", {}),
    ("mock", "openai", {"mcp-server": {"OPENAI_API_KEY": "key-server"}}),
    ("openai", "mock", {"mcp-host": {"OPENAI_API_KEY": "key-host"}}),
    ("openai", "openai", {
        "mcp-host": {"OPENAI_API_KEY": "key-host"}, "mcp-server": {"OPENAI_API_KEY": "key-server"},
    }),
    ("openai", "foundry", {
        "mcp-host": {"OPENAI_API_KEY": "key-host"}, "mcp-server": {"SERVER_FOUNDRY_ACCESS_TOKEN": "token-server"},
    }),
    ("foundry", "openai", {
        "mcp-host": {"HOST_FOUNDRY_ACCESS_TOKEN": "token-host"}, "mcp-server": {"OPENAI_API_KEY": "key-server"},
    }),
    ("foundry", "foundry", {
        "mcp-host": {"HOST_FOUNDRY_ACCESS_TOKEN": "token-host"},
        "mcp-server": {"SERVER_FOUNDRY_ACCESS_TOKEN": "token-server"},
    }),
])
def test_credentials_follow_each_local_yaml(monkeypatch, local_yaml, host, server, expected):
    local_yaml("host", host)
    local_yaml("server", server)
    monkeypatch.setenv("OPENAI_API_KEY", "unscoped-key")
    monkeypatch.setenv("APP_PROFILE", "prod")
    for prefix in ("HOST", "SERVER"):
        monkeypatch.setenv(f"{prefix}_LLM__PROVIDER", "openai")
        monkeypatch.setenv(f"{prefix}_SECURITY__ALLOWED_HOSTS", '["untrusted.example"]')
    environments = demo_config.configure(keys=CAS_KEYS)

    recipients = {}
    for name, settings in environments.items():
        env = demo_config.local_environment() | settings
        assert env["APP_PROFILE"] == "local"
        secrets = {k: v for k, v in env.items() if k.endswith(("OPENAI_API_KEY", "FOUNDRY_ACCESS_TOKEN"))}
        if secrets:
            recipients[name] = secrets
        assert not {key for key in env if key.startswith(("HOST_", "SERVER_", "GATEWAY_")) and "__" in key}
        assert "FRAUD_MOCKS_PORT" not in env
    assert recipients == expected


@pytest.mark.parametrize("target, load", [("host", load_host), ("server", load_server)])
def test_only_the_selected_yaml_can_authorize_openai(monkeypatch, local_yaml, target, load):
    monkeypatch.setenv(f"{target.upper()}_SECURITY__ALLOWED_HOSTS", '["api.openai.com"]')
    local_yaml(target, "openai", allowed=[])
    with pytest.raises(RuntimeError, match="security.allowed_hosts"):
        demo_config.configure(keys=CAS_KEYS)

    local_yaml(target, "openai")
    environments = demo_config.configure(keys=CAS_KEYS)
    monkeypatch.setattr(os, "environ", demo_config.local_environment() | environments[f"mcp-{target}"])
    settings = load()
    assert settings.profile == "local"
    assert settings.llm.provider == "openai"
    assert settings.llm.openai.model == f"test-{target}"


@pytest.mark.parametrize("endpoint", ["http://localhost:8400", "http://127.0.0.1:8400", "http://[::1]:8400"])
def test_loopback_foundry_never_receives_a_token(local_yaml, endpoint):
    for target in ("host", "server"):
        local_yaml(target, "foundry", endpoint=endpoint, allowed=[])
    envs = demo_config.configure(keys=CAS_KEYS)
    for env in envs.values():
        assert not any(key.endswith(("OPENAI_API_KEY", "FOUNDRY_ACCESS_TOKEN")) for key in env)


def test_catalog_without_model_ignores_unused_provider(monkeypatch, local_yaml):
    local_yaml("server", "openai")
    monkeypatch.delitem(registry.REQUIRED_BY, "llm")
    monkeypatch.delenv("SERVER_OPENAI_API_KEY")
    env = demo_config.configure(keys=CAS_KEYS)["mcp-server"]
    assert "OPENAI_API_KEY" not in env


@pytest.mark.parametrize("target", ["host", "server"])
@pytest.mark.parametrize("endpoint,reason", [
    ("http://model.example.test", "HTTPS"),
    ("https://other.example.test", "security.allowed_hosts"),
])
def test_unauthorized_foundry_is_rejected_before_delivery(local_yaml, target, endpoint, reason):
    local_yaml(target, "foundry", endpoint=endpoint)
    with pytest.raises(RuntimeError, match=reason):
        demo_config.configure(keys=CAS_KEYS)


@pytest.mark.parametrize("target", ["host", "server"])
@pytest.mark.parametrize("provider, suffix", [("openai", "OPENAI_API_KEY"), ("foundry", "FOUNDRY_ACCESS_TOKEN")])
@pytest.mark.parametrize("value", [None, "sk-...masked", "not a credential"])
def test_missing_or_invalid_credential_stops_before_start(tmp_path, monkeypatch, local_yaml, target, provider, suffix, value):
    local_yaml(target, provider)
    variable = f"{target.upper()}_{suffix}"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(demo_config, "ROOT", tmp_path)
    (tmp_path / ".env").write_text(f"{variable}=file-key\n")
    monkeypatch.setenv("OPENAI_API_KEY", "global-key")
    if value is None:
        monkeypatch.delenv(variable)
    else:
        monkeypatch.setenv(variable, value)
    with pytest.raises(RuntimeError, match=variable) as error:
        demo_config.configure(keys=CAS_KEYS)
    if value:
        assert value not in str(error.value)
