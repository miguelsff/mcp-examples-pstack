from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, HttpUrl, PositiveInt

from mcp_server.settings import Endpoint, NonBlank, Seconds, Settings, _reject_boolean, _Section


class FraudSettings(_Section):
    duplicate_window_seconds: Annotated[PositiveInt, BeforeValidator(_reject_boolean)]


class ClientsSettings(_Section):
    bank_url: Endpoint
    payment_url: Endpoint
    notification_url: Endpoint
    timeout_seconds: Seconds


class OllamaSettings(_Section):
    base_url: Endpoint
    model: NonBlank


class FoundrySettings(_Section):
    endpoint: Endpoint
    deployment: NonBlank


class LlmSettings(_Section):
    provider: Literal["mock", "ollama", "foundry"]
    temperature: Annotated[float, Field(ge=0, allow_inf_nan=False), BeforeValidator(_reject_boolean)]
    timeout_seconds: Seconds
    ollama: OllamaSettings | None = None
    foundry: FoundrySettings | None = None


class DemoSettings(Settings):
    fraud: FraudSettings
    clients: ClientsSettings
    llm: LlmSettings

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
            "local": ("mock", "ollama"),
            "test": ("mock",),
            "prod": ("foundry",),
        }
        if provider not in allowed_providers[self.profile]:
            raise ValueError(f"llm.provider is incompatible with the {self.profile} profile")
        if provider == "ollama" and self.llm.ollama is None:
            raise ValueError("llm.ollama requires base_url and model")
        if provider == "foundry" and self.llm.foundry is None:
            raise ValueError("llm.foundry requires endpoint and deployment")
        if self.llm.ollama is not None:
            endpoints["llm.ollama.base_url"] = self.llm.ollama.base_url
        if self.llm.foundry is not None:
            endpoints["llm.foundry.endpoint"] = self.llm.foundry.endpoint
        return endpoints
