import pytest
from mcp_server.infrastructure.config.settings import Settings
from pydantic import ValidationError


@pytest.mark.parametrize(
    "values",
    [
        {"http_timeout_seconds": 0},
        {"llm_timeout_seconds": -1},
        {"llm_timeout_seconds": float("inf")},
        {"port": 0},
        {"port": 65536},
        {"accounts_api_base_url": "file:///tmp/data"},
        {"llm_base_url": "https://user:secret@example.com/v1"},
    ],
)
def test_invalid_settings_fail_early(values):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_secret_is_hidden_and_llm_timeout_is_explicit():
    settings = Settings(_env_file=None, llm_api_key="private-test-key")
    assert "private-test-key" not in repr(settings)
    assert "private-test-key" not in settings.model_dump_json()
    assert settings.llm_api_key.get_secret_value() == "private-test-key"
    assert settings.llm_timeout_seconds == 30
