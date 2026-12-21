import os
from ipaddress import ip_address
from pathlib import Path
from typing import Annotated, ClassVar, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)
from pydantic_settings import (
    BaseSettings,
    InitSettingsSource,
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


def _validate_endpoint(url: HttpUrl) -> HttpUrl:
    if any(part is not None for part in (url.username, url.password, url.query, url.fragment)):
        raise ValueError("endpoint URLs must omit credentials, query strings, and fragments")
    if url.port == 0:
        raise ValueError("endpoint port must be positive")
    return url


Endpoint = Annotated[HttpUrl, AfterValidator(_validate_endpoint)]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class HttpSettings(_Section):
    host: NonBlank
    port: Port


class SecuritySettings(_Section):
    cas_url: Endpoint
    allowed_hosts: tuple[NonBlank, ...] = ()

    def require_https(self, field: str, url: HttpUrl) -> None:
        if url.scheme != "https":
            raise ValueError(f"{field} must use HTTPS")
        if url.host is None or url.host.lower() not in {host.lower() for host in self.allowed_hosts}:
            raise ValueError(f"{field} must use a host listed in security.allowed_hosts")


class McpSettings(_Section):
    gateway_url: Endpoint
    timeout_seconds: Seconds
    scenario_reads: tuple[NonBlank, ...] = ()


class OllamaSettings(_Section):
    base_url: Endpoint
    model: NonBlank


def _foundry_resource(url: HttpUrl) -> HttpUrl:
    if url.path not in ("/", "/openai/v1", "/openai/v1/"):
        raise ValueError("Expected the Azure resource URL or its /openai/v1/ base")
    return HttpUrl(str(url).rstrip("/").removesuffix("/openai/v1"))


class FoundrySettings(_Section):
    endpoint: Annotated[Endpoint, AfterValidator(_foundry_resource)]
    deployment: NonBlank


class OpenAISettings(_Section):
    endpoint: ClassVar[HttpUrl] = HttpUrl("https://api.openai.com/v1/chat/completions")
    model: NonBlank


class LlmSettings(_Section):
    provider: Literal["mock", "ollama", "foundry", "openai"]
    timeout_seconds: Seconds = 5.0
    mock_url: Endpoint | None = None
    temperature: Annotated[float, Field(ge=0, allow_inf_nan=False), BeforeValidator(_reject_boolean)]
    ollama: OllamaSettings | None = None
    foundry: FoundrySettings | None = None
    openai: OpenAISettings | None = None


class LoggingSettings(_Section):
    level: Literal["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG", "NOTSET"] = "INFO"


def _yaml_source(settings_cls: type[BaseSettings], name: str) -> YamlConfigSettingsSource:
    directory = Path(os.environ.get("HOST_CONFIG_DIR", _CONFIG_DIR))
    if not directory.is_absolute():
        raise ValueError("HOST_CONFIG_DIR must be an absolute path")
    path = directory / name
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
        env_prefix="HOST_",
        env_nested_delimiter="__",
        extra="forbid",
        hide_input_in_errors=True,
    )

    profile: Literal["local", "test", "connected", "prod"]
    http: HttpSettings
    security: SecuritySettings
    mcp: McpSettings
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
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        profile = os.environ.get("APP_PROFILE", "local")
        if profile not in ("local", "test", "connected", "prod"):
            raise ValueError("APP_PROFILE must be local, test, connected, or prod")
        return (
            InitSettingsSource(settings_cls, {"profile": profile}),
            env_settings,
            _yaml_source(settings_cls, f"application-{profile}.yaml"),
            _yaml_source(settings_cls, "application.yaml"),
        )

    @model_validator(mode="after")
    def validate_profile(self) -> Self:
        endpoints = {
            "mcp.gateway_url": self.mcp.gateway_url,
            "security.cas_url": self.security.cas_url,
        }
        provider = self.llm.provider
        allowed_providers = {
            "local": ("mock", "ollama", "foundry"),
            "test": ("mock",),
            "connected": ("mock", "foundry", "openai"),
            "prod": ("foundry",),
        }
        if provider not in allowed_providers[self.profile]:
            raise ValueError(f"llm.provider is incompatible with the {self.profile} profile")
        if provider == "mock" and self.llm.mock_url is None:
            raise ValueError("llm.mock_url is required")
        if self.llm.mock_url is not None:
            endpoints["llm.mock_url"] = self.llm.mock_url
        if provider == "ollama" and self.llm.ollama is None:
            raise ValueError("llm.ollama requires base_url and model")
        if provider == "foundry" and self.llm.foundry is None:
            raise ValueError("llm.provider=foundry requires llm.foundry.endpoint and deployment")
        if provider == "openai":
            if self.llm.openai is None:
                raise ValueError("llm.openai.model is required")
            self.security.require_https("llm.openai", self.llm.openai.endpoint)
        if self.llm.ollama is not None:
            endpoints["llm.ollama.base_url"] = self.llm.ollama.base_url
        if self.llm.foundry is not None:
            endpoint = self.llm.foundry.endpoint
            if self.profile in ("connected", "prod") and _is_loopback(endpoint.host or ""):
                raise ValueError("llm.foundry.endpoint cannot use loopback in a connected environment")
            if self.profile == "connected":
                self.security.require_https("llm.foundry.endpoint", endpoint)
            else:
                endpoints["llm.foundry.endpoint"] = endpoint

        if self.profile == "prod":
            if not self.security.allowed_hosts:
                raise ValueError("security.allowed_hosts is required in prod")
            for field, url in endpoints.items():
                self.security.require_https(field, url)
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
        raise ValueError("Invalid HOST_ environment settings") from None
