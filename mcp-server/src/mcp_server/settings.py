import os
from ipaddress import ip_address
from json import JSONDecodeError
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal, Self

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
    EnvSettingsSource,
    InitSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    SettingsError,
)
from yaml import YAMLError, safe_load

if TYPE_CHECKING:
    from .registry import Settings as CatalogSettings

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


class _Environment(EnvSettingsSource):
    def decode_complex_value(self, field_name, field, value):
        try:
            return super().decode_complex_value(field_name, field, value)
        except JSONDecodeError:
            # El modelo conoce la clave completa y si está activa. Nunca mostrar el valor.
            return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        title="MCP Server",
        env_prefix="SERVER_",
        env_nested_delimiter="__",
        extra="forbid",
        hide_input_in_errors=True,
    )

    profile: Literal["local", "test", "connected", "prod"]
    http: HttpSettings
    security: SecuritySettings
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
            raise ValueError("MCP Server: APP_PROFILE must be local, test, connected, or prod")
        return (
            InitSettingsSource(settings_cls, {"profile": profile}),
            _Environment(settings_cls),
            _yaml_source(settings_cls, f"application-{profile}.yaml"),
            _yaml_source(settings_cls, "application.yaml"),
        )

    def endpoints(self) -> dict[str, HttpUrl]:
        return {"security.cas_url": self.security.cas_url}

    @property
    def timeout_seconds(self) -> float:
        return 5.0

    @model_validator(mode="after")
    def validate_profile(self) -> Self:
        endpoints = self.endpoints()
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


def load_settings() -> "CatalogSettings":
    from .registry import Settings as CatalogSettings

    try:
        return CatalogSettings()
    except SettingsError:
        raise ValueError("MCP Server: invalid SERVER_ environment settings") from None
