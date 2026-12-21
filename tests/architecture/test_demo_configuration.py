"""El lanzador selecciona perfiles y entrega secretos, no configura los modelos."""
import os
import sys
from shutil import copyfile

import pytest
import yaml

from dev import stack

sys.path.insert(0, str(stack.ROOT / "mcp-host/src"))

from mcp_host.settings import load_settings as load_host
from mcp_server.settings import load_settings as load_server


@pytest.mark.parametrize("target, load", [("host", load_host), ("server", load_server)])
def test_only_the_selected_yaml_can_authorize_openai(tmp_path, monkeypatch, target, load):
    prefix = target.upper()
    source = stack.ROOT / f"mcp-{target}/config"
    copyfile(source / "application.yaml", tmp_path / "application.yaml")
    profile = tmp_path / "application-connected.yaml"
    data = yaml.safe_load((source / profile.name).read_text(encoding="utf-8"))
    data["llm"]["provider"] = "mock"
    data["llm"]["openai"]["model"] = f"test-{target}"
    data["security"]["allowed_hosts"] = []
    profile.write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setenv(f"{prefix}_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv(f"{prefix}_OPENAI_API_KEY", "test-key")
    monkeypatch.setenv(f"{prefix}_LLM__PROVIDER", "openai")
    monkeypatch.setenv(f"{prefix}_SECURITY__ALLOWED_HOSTS", '["api.openai.com"]')

    environments = stack.configure(tmp_path, stack.PORTS, openai=target)
    process_env = stack.local_environment() | environments[f"mcp-{target}"]
    monkeypatch.setattr(os, "environ", process_env)

    settings = load()
    assert settings.llm.provider == "mock"
    assert settings.security.allowed_hosts == ()
    data["llm"]["provider"] = "openai"
    profile.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="security.allowed_hosts"):
        load()

    data["security"]["allowed_hosts"] = ["api.openai.com"]
    profile.write_text(yaml.safe_dump(data), encoding="utf-8")
    settings = load()
    assert settings.llm.provider == "openai"
    assert settings.llm.openai.model == f"test-{target}"


@pytest.mark.parametrize("selection", [None, "host", "server", "both"])
@pytest.mark.parametrize("dynamic", [False, True])
def test_launcher_leaves_model_and_allowed_hosts_to_each_yaml(tmp_path, monkeypatch, selection, dynamic):
    monkeypatch.setenv("OPENAI_API_KEY", "global-test-key")
    for prefix in ("HOST", "SERVER"):
        monkeypatch.setenv(f"{prefix}_OPENAI_API_KEY", f"test-{prefix}")
        monkeypatch.setenv(f"{prefix}_LLM__PROVIDER", "openai")
        monkeypatch.setenv(f"{prefix}_SECURITY__ALLOWED_HOSTS", '["untrusted.example"]')
    ports = {name: port + 1 for name, port in stack.PORTS.items()} if dynamic else stack.PORTS

    environments = stack.configure(tmp_path, ports, openai=selection)

    for target in ("host", "server"):
        env = stack.local_environment() | environments[f"mcp-{target}"]
        assert env["APP_PROFILE"] == ("connected" if selection in (target, "both") else "local")
        prefix = target.upper()
        assert f"{prefix}_SECURITY" not in env
        assert f"{prefix}_SECURITY__ALLOWED_HOSTS" not in env
        assert f"{prefix}_LLM" not in env
        assert not {k for k in env if k.startswith(f"{prefix}_LLM__") and k != f"{prefix}_LLM__MOCK_URL"}


@pytest.mark.parametrize("selection, expected", [
    (None, {}),
    ("host", {"mcp-host": "test-chat"}),
    ("server", {"mcp-server": "test-summary"}),
    ("both", {"mcp-host": "test-chat", "mcp-server": "test-summary"}),
])
def test_credentials_are_scoped_to_the_selected_processes(tmp_path, monkeypatch, selection, expected):
    monkeypatch.setenv("HOST_OPENAI_API_KEY", "test-chat")
    monkeypatch.setenv("SERVER_OPENAI_API_KEY", "test-summary")
    monkeypatch.setenv("OPENAI_API_KEY", "unscoped-key")

    environments = stack.configure(tmp_path, stack.PORTS, openai=selection)

    recipients = {}
    for name, settings in environments.items():
        env = stack.local_environment() | settings
        assert "HOST_OPENAI_API_KEY" not in env and "SERVER_OPENAI_API_KEY" not in env
        if "OPENAI_API_KEY" in env:
            recipients[name] = env["OPENAI_API_KEY"]
    assert recipients == expected


@pytest.mark.parametrize("source", ["file", "environment"])
def test_a_shared_key_cannot_replace_a_missing_process_credential(tmp_path, monkeypatch, source):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(stack, "ROOT", tmp_path)
    monkeypatch.delenv("SERVER_OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("HOST_OPENAI_API_KEY", "test-chat")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    if source == "file":
        (tmp_path / ".env").write_text("OPENAI_API_KEY=unscoped-key\nSERVER_OPENAI_API_KEY=file-key\n")
    else:
        monkeypatch.setenv("OPENAI_API_KEY", "unscoped-key")

    with pytest.raises(RuntimeError, match="SERVER_OPENAI_API_KEY"):
        stack.configure(tmp_path, stack.PORTS, openai="both")
