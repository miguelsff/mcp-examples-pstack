from pydantic import HttpUrl, ValidationError, field_validator, model_validator

from mcp_server.features.settings import DemoSettings, validation_detail
from mcp_server.settings import _is_loopback
from mcp_server.shared.llm.settings import LlmSettings


class SummarySettings(DemoSettings):
    llm: LlmSettings

    @model_validator(mode="before")
    @classmethod
    def require_provider(cls, data):
        return {"llm": {}, **data}

    @field_validator("llm", mode="wrap")
    @classmethod
    def require_summary_model(cls, value, handler):
        try:
            return handler(value)
        except ValidationError as exc:
            field, reason = validation_detail("llm", exc)
            raise ValueError(f"summarize_case: {field}: {reason}") from None

    def endpoints(self) -> dict[str, HttpUrl]:
        endpoints = super().endpoints()
        provider = self.llm.provider
        allowed_providers = {
            "local": ("mock", "ollama", "foundry"),
            "test": ("mock",),
            "connected": ("mock", "foundry", "openai"),
            "prod": ("foundry",),
        }
        if provider not in allowed_providers[self.profile]:
            raise ValueError(f"summarize_case: llm.provider is incompatible with the {self.profile} profile")
        if provider == "mock" and self.llm.mock_url is None:
            raise ValueError("summarize_case: llm.mock_url is required")
        if self.llm.mock_url is not None:
            endpoints["summarize_case: llm.mock_url"] = self.llm.mock_url
        if provider == "ollama" and self.llm.ollama is None:
            raise ValueError("summarize_case: llm.ollama requires base_url and model")
        if provider == "foundry" and self.llm.foundry is None:
            raise ValueError("summarize_case: llm.provider=foundry requires llm.foundry.endpoint and deployment")
        if provider == "openai":
            if self.llm.openai is None:
                raise ValueError("summarize_case: llm.openai.model is required")
            self.security.require_https("summarize_case: llm.openai", self.llm.openai.endpoint)
        if self.llm.ollama is not None:
            endpoints["summarize_case: llm.ollama.base_url"] = self.llm.ollama.base_url
        if self.llm.foundry is not None:
            endpoint = self.llm.foundry.endpoint
            if self.profile in ("connected", "prod") and _is_loopback(endpoint.host or ""):
                raise ValueError("summarize_case: llm.foundry.endpoint cannot use loopback in a connected environment")
            if self.profile == "connected":
                self.security.require_https("summarize_case: llm.foundry.endpoint", endpoint)
            else:
                endpoints["summarize_case: llm.foundry.endpoint"] = endpoint
        return endpoints
