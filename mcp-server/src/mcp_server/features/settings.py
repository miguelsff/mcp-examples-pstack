from typing import Annotated

from pydantic import BeforeValidator, HttpUrl, PositiveInt, ValidationError, field_validator

from mcp_server.settings import Endpoint, Seconds, Settings, _is_loopback, _reject_boolean, _Section
from mcp_server.shared.llm.settings import LlmSettings


class FraudSettings(_Section):
    duplicate_window_seconds: Annotated[PositiveInt, BeforeValidator(_reject_boolean)]


class ClientsSettings(_Section):
    bank_url: Endpoint
    bank_timeout_seconds: Seconds | None = None
    payment_url: Endpoint
    payment_timeout_seconds: Seconds | None = None
    notification_url: Endpoint
    timeout_seconds: Seconds


class DemoSettings(Settings):
    fraud: FraudSettings
    clients: ClientsSettings
    llm: LlmSettings

    @field_validator("llm", mode="wrap")
    @classmethod
    def require_summary_model(cls, value, handler):
        try:
            return handler(value)
        except ValidationError as exc:
            error = exc.errors(include_input=False, include_url=False)[0]
            field = ".".join(map(str, ("llm", *error["loc"])))
            raise ValueError(f"summarize_case: {field}: {error['msg']}") from None

    @property
    def timeout_seconds(self) -> float:
        return self.clients.timeout_seconds

    def endpoints(self) -> dict[str, HttpUrl]:
        endpoints = {
            **super().endpoints(),
            "clients.bank_url": self.clients.bank_url,
            "clients.payment_url": self.clients.payment_url,
            "clients.notification_url": self.clients.notification_url,
        }
        provider = self.llm.provider
        allowed_providers = {
            "local": ("mock", "ollama", "foundry"),
            "test": ("mock",),
            "connected": ("mock", "foundry"),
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
