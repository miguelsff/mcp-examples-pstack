"""La plantilla de cálculo aplica los mismos requisitos de arranque sin el ejemplo."""
import subprocess
import sys

import pytest

from isolated import prepare_server


@pytest.mark.parametrize("key, value, reason", [
    ("MCP_PUBLIC_KEY_FILE", None, "required"),
    ("MCP_PUBLIC_KEY_FILE", "private-value", "read"),
    ("MCP_GATEWAY_SERVER_TOKEN", None, "required"),
    ("MCP_SERVER_CAS_TOKEN", "private-value\n", "invalid"),
    ("MCP_AUDIENCE", " ", "invalid"),
])
def test_common_credentials_fail_before_publication(tmp_path, registry, key, value, reason):
    _, _, env = prepare_server(tmp_path, registry)
    if value is None:
        del env[key]
    else:
        env[key] = value
    assert_rejected(tmp_path, env, key, reason)


@pytest.mark.parametrize("yaml, key, reason", [
    ("security: {}\n", "security.cas_url", "required"),
    ("security: {cas_url: private-value}\n", "security.cas_url", "valid URL"),
    ("security: {cas_url: http://127.0.0.1:0/cas}\n", "security.cas_url", "port"),
    ("security: [private-value\n", "application-test.yaml", "YAML"),
])
def test_common_configuration_is_mandatory(tmp_path, registry, yaml, key, reason):
    _, _, env = prepare_server(tmp_path, registry)
    (tmp_path / "config/application-test.yaml").write_text(yaml, encoding="utf-8")
    assert_rejected(tmp_path, env, key, reason)


def assert_rejected(tmp_path, env, key, reason):
    result = subprocess.run(
        [sys.executable, "-I", "-c",
         "import sys; sys.path.insert(0, 'src'); from mcp_server.server import create_app; create_app()"],
        cwd=tmp_path, env=env, capture_output=True, timeout=30,
    )
    assert result.returncode != 0
    error = result.stderr.decode(errors="replace")
    assert "private-value" not in error
    assert "MCP Server" in error and key in error and reason in error
