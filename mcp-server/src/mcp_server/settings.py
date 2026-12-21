import os
from ipaddress import ip_address
from json import JSONDecodeError
from pathlib import Path
from typing import Annotated, ClassVar, Literal, Self, final, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    HttpUrl,
    PositiveInt,
    StringConstraints,
    ValidationError,
    model_validator,
)
from pydantic_settings import (
    BaseSettings,
    EnvSettingsSource,
    InitSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    SettingsError,
)
from yaml import YAMLError, safe_load

_CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


def _reject_boolean(value: object) -> object:
    if isinstance(value, bool):
        raise ValueError("expected a number, got a boolean")
    return value


Profile = Literal["local", "test", "prod"]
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
    path: Annotated[str, StringConstraints(pattern=r"^/([^/\s?#][^\s?#]*)?$")]


class SecuritySettings(_Section):
    cas_url: Endpoint
    context_timeout_seconds: Seconds | None = None
    allowed_hosts: tuple[NonBlank, ...] = ()

    def require_https(self, field: str, url: HttpUrl) -> None:
        if url.scheme != "https":
            raise ValueError(f"{field} must use HTTPS")
        if url.host is None or url.host.lower() not in {host.lower() for host in self.allowed_hosts}:
            raise ValueError(f"{field} must use a host listed in security.allowed_hosts")

    def check_service(self, profile: Profile, field: str, url: HttpUrl) -> None:
        if profile == "prod":
            self.require_https(field, url)
        elif not _is_loopback(url.host or ""):
            raise ValueError(f"{field} must use loopback outside prod")


class ClientsSettings(_Section):
    bank_url: Endpoint | None = None
    bank_timeout_seconds: Seconds | None = None
    payment_url: Endpoint | None = None
    payment_timeout_seconds: Seconds | None = None
    timeout_seconds: Seconds | None = None


class FraudSettings(_Section):
    duplicate_window_seconds: Annotated[PositiveInt, BeforeValidator(_reject_boolean)] | None = None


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
    timeout_seconds: Seconds
    mock_url: Endpoint | None = None
    temperature: Annotated[float, Field(ge=0, allow_inf_nan=False), BeforeValidator(_reject_boolean)] = 0.2
    ollama: OllamaSettings | None = None
    foundry: FoundrySettings | None = None
    openai: OpenAISettings | None = None

    def validate_provider(self, profile: Profile, security: SecuritySettings) -> None:
        required = {"test": "mock", "prod": "foundry"}.get(profile)
        if required and self.provider != required:
            raise ValueError(f"llm.provider is incompatible with the {profile} profile")
        if self.provider == "mock" and self.mock_url is None:
            raise ValueError("llm.mock_url is required")
        if self.provider == "ollama" and self.ollama is None:
            raise ValueError("llm.ollama requires base_url and model")
        if self.provider == "foundry" and self.foundry is None:
            raise ValueError("llm.provider=foundry requires llm.foundry.endpoint and deployment")
        if self.provider == "openai":
            if self.openai is None:
                raise ValueError("llm.openai.model is required")
            security.require_https("llm.openai", self.openai.endpoint)

        if self.mock_url is not None:
            security.check_service(profile, "llm.mock_url", self.mock_url)
        if self.ollama is not None:
            security.check_service(profile, "llm.ollama.base_url", self.ollama.base_url)
        if self.foundry is not None:
            url = self.foundry.endpoint
            loopback = _is_loopback(url.host or "")
            if profile == "prod" and loopback:
                raise ValueError("llm.foundry.endpoint cannot use loopback in prod")
            if profile == "local" and not loopback:
                security.require_https("llm.foundry.endpoint", url)
            else:
                security.check_service(profile, "llm.foundry.endpoint", url)


class LoggingSettings(_Section):
    level: Literal["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG", "NOTSET"] = "INFO"


def _yaml_source(settings_cls: type[BaseSettings], name: str) -> InitSettingsSource:
    directory = Path(os.environ.get("SERVER_CONFIG_DIR", _CONFIG_DIR))
    if not directory.is_absolute():
        raise ValueError("MCP Server: SERVER_CONFIG_DIR must be an absolute path")
    path = directory / name
    try:
        data = safe_load(path.read_text(encoding="utf-8"))
        if data is not None and (not isinstance(data, dict) or not all(isinstance(key, str) for key in data)):
            raise ValueError
        return InitSettingsSource(settings_cls, data or {})
    except FileNotFoundError:
        raise ValueError(f"MCP Server: Missing settings file {name}") from None
    except OSError:
        raise ValueError(f"MCP Server: cannot read {name}") from None
    except (YAMLError, ValueError, AttributeError, TypeError, RecursionError, OverflowError):
        raise ValueError(f"MCP Server: {name} must contain a valid UTF-8 YAML mapping with text keys") from None


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


class _DeferredValidationEnv(EnvSettingsSource):
    def decode_complex_value(self, field_name, field, value):
        try:
            return super().decode_complex_value(field_name, field, value)
        except JSONDecodeError:
            return value


def _active_sections(data: dict, required: dict[str, str]) -> dict:
    values = data.copy()
    if "llm" not in required:
        values.pop("llm", None)
    if "window" not in required:
        values.pop("fraud", None)
    if not {"bank", "payment"} & required.keys():
        values.pop("clients", None)
    elif isinstance(clients := values.get("clients"), dict):
        clients = clients.copy()
        for name in ("bank", "payment"):
            if name not in required:
                clients.pop(f"{name}_url", None)
                clients.pop(f"{name}_timeout_seconds", None)
        values["clients"] = clients
    return values


@final
class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        title="MCP Server",
        env_prefix="SERVER_",
        env_nested_delimiter="__",
        extra="forbid",
        hide_input_in_errors=True,
    )

    profile: Profile
    http: HttpSettings
    security: SecuritySettings
    clients: ClientsSettings = Field(default_factory=ClientsSettings)
    fraud: FraudSettings = Field(default_factory=FraudSettings)
    llm: LlmSettings | None = None
    logging: LoggingSettings = Field(default_factory=LoggingSettings)

    @classmethod
    def settings_customise_sources(cls, settings_cls, **_) -> tuple[PydanticBaseSettingsSource, ...]:
        profile = os.environ.get("APP_PROFILE", "local")
        if profile not in get_args(Profile):
            raise ValueError("MCP Server: APP_PROFILE must be local, test, or prod")
        return cls._sources(profile, _DeferredValidationEnv(settings_cls))

    @classmethod
    def _sources(cls, profile: Profile, *overrides: PydanticBaseSettingsSource) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            InitSettingsSource(cls, {"profile": profile}),
            *overrides,
            _yaml_source(cls, f"application-{profile}.yaml"),
            _yaml_source(cls, "application.yaml"),
        )

    @property
    def timeout_seconds(self) -> float:
        return self.clients.timeout_seconds or 5.0

    @model_validator(mode="wrap")
    @classmethod
    def validate_catalog(cls, data, handler) -> Self:
        from . import registry

        required = getattr(registry, "REQUIRED_BY", {})
        try:
            settings = handler(_active_sections(data, required))
        except ValidationError as exc:
            error = exc.errors(include_input=False, include_url=False)[0]
            field = ".".join(map(str, error["loc"]))
            section, _, key = field.partition(".")
            if section == "clients":
                resource = "payment" if key.startswith("payment") or "bank" not in required else "bank"
            elif section == "fraud":
                resource = "window"
            elif section == "llm":
                resource = "llm"
            else:
                raise
            owner = required.get(resource, "MCP Server")
            raise ValueError(f"{owner}: {field}: {error['msg']}") from None

        settings.validate_services(required)
        return settings

    def validate_services(self, required: dict[str, str]) -> None:
        if self.profile == "prod" and not self.security.allowed_hosts:
            raise ValueError("security.allowed_hosts is required in prod")
        if self.profile != "prod" and not _is_loopback(self.http.host):
            raise ValueError("http.host must use loopback outside prod")
        self.security.check_service(self.profile, "security.cas_url", self.security.cas_url)

        if "window" in required and self.fraud.duplicate_window_seconds is None:
            raise ValueError(f"{required['window']}: fraud.duplicate_window_seconds is required")
        for name, url in (("bank", self.clients.bank_url), ("payment", self.clients.payment_url)):
            if name not in required:
                continue
            tool = required[name]
            field = f"{tool}: clients.{name}_url"
            if url is None:
                raise ValueError(f"{field} is required")
            if self.clients.timeout_seconds is None:
                raise ValueError(f"{tool}: clients.timeout_seconds is required")
            self.security.check_service(self.profile, field, url)

        if "llm" in required:
            if self.llm is None:
                raise ValueError(f"{required['llm']}: llm.provider is required")
            try:
                self.llm.validate_provider(self.profile, self.security)
            except ValueError as exc:
                raise ValueError(f"{required['llm']}: {exc}") from None


def load_local_settings() -> Settings:
    return Settings(_build_sources=(Settings._sources("local"), {}))


def local_model_credential() -> str | None:
    llm = load_local_settings().llm
    if llm is None:
        return None
    if llm.provider == "openai":
        return "SERVER_OPENAI_API_KEY"
    if llm.provider == "foundry" and llm.foundry and not _is_loopback(llm.foundry.endpoint.host or ""):
        return "SERVER_FOUNDRY_ACCESS_TOKEN"
    return None


def load_settings() -> Settings:
    try:
        return Settings()
    except SettingsError:
        raise ValueError("MCP Server: invalid SERVER_ environment settings") from None
