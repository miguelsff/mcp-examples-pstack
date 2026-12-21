import os
from collections.abc import Callable
from ipaddress import ip_address
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    HttpUrl,
    PositiveInt,
    StringConstraints,
    model_validator,
)
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    SettingsError,
    YamlConfigSettingsSource,
)
from yaml import YAMLError

_CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


def _reject_boolean(value: object) -> object:
    if isinstance(value, bool):
        raise ValueError("expected a number, got a boolean")
    return value


NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Port = Annotated[int, Field(ge=1, le=65535), BeforeValidator(_reject_boolean)]
Seconds = Annotated[float, Field(gt=0, allow_inf_nan=False), BeforeValidator(_reject_boolean)]


def _without_credentials(url: HttpUrl) -> HttpUrl:
    if any(part is not None for part in (url.username, url.password, url.query, url.fragment)):
        raise ValueError("endpoint URLs must omit credentials, query strings, and fragments")
    return url


Endpoint = Annotated[HttpUrl, AfterValidator(_without_credentials)]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class HttpSettings(_Section):
    host: NonBlank
    port: Port
    path: Annotated[str, StringConstraints(pattern=r"^/([^/\s?#][^\s?#]*)?$")]


class SecuritySettings(_Section):
    cas_url: Endpoint
    allowed_hosts: tuple[NonBlank, ...] = ()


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


class LoggingSettings(_Section):
    level: Literal["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG", "NOTSET"] = "INFO"


def _yaml_source(settings_cls: type[BaseSettings], name: str) -> YamlConfigSettingsSource:
    path = _CONFIG_DIR / name
    if not path.is_file():
        raise ValueError(f"Missing settings file {name}")
    try:
        return YamlConfigSettingsSource(settings_cls, yaml_file=path)
    except (YAMLError, OSError, ValueError, AttributeError, TypeError):
        raise ValueError(f"Invalid settings file {name}. Expected a YAML mapping.") from None


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SERVER_",
        env_nested_delimiter="__",
        extra="forbid",
        hide_input_in_errors=True,
    )

    profile: Literal["local", "test", "prod"]
    http: HttpSettings
    security: SecuritySettings
    fraud: FraudSettings
    clients: ClientsSettings
    llm: LlmSettings
    logging: LoggingSettings = Field(default_factory=LoggingSettings)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource | Callable[[], dict[str, str]], ...]:
        profile = os.environ.get("APP_PROFILE", "local")
        if profile not in ("local", "test", "prod"):
            raise ValueError("APP_PROFILE must be local, test, or prod")
        return (
            lambda: {"profile": profile},
            env_settings,
            _yaml_source(settings_cls, f"application-{profile}.yaml"),
            _yaml_source(settings_cls, "application.yaml"),
        )

    @model_validator(mode="after")
    def validate_profile(self) -> Self:
        endpoints = {
            "security.cas_url": self.security.cas_url,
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

        if self.profile == "prod":
            allowed_hosts = {host.lower() for host in self.security.allowed_hosts}
            if not allowed_hosts:
                raise ValueError("security.allowed_hosts is required in prod")
            for field, url in endpoints.items():
                if url.scheme != "https":
                    raise ValueError(f"{field} must use HTTPS in prod")
                if url.host is None or url.host.lower() not in allowed_hosts:
                    raise ValueError(f"{field} must use a host listed in security.allowed_hosts")
        else:
            if not _is_loopback(self.http.host):
                raise ValueError("http.host must use loopback outside prod")
            for field, url in endpoints.items():
                if url.host is None or not _is_loopback(url.host):
                    raise ValueError(f"{field} must use loopback outside prod")
        return self


def load_settings() -> Settings:
    try:
        return Settings()
    except SettingsError:
        raise ValueError("Invalid SERVER_ environment settings") from None
