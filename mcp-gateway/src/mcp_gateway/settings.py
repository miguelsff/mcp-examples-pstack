import os
from ipaddress import ip_address
from pathlib import Path
from typing import Annotated, Literal, Self, final, get_args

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
    opa_url: Endpoint
    publication_file: Path = _CONFIG_DIR / "publication.yaml"
    allowed_hosts: tuple[NonBlank, ...] = ()


class ProxySettings(_Section):
    server_url: Endpoint
    timeout_seconds: Seconds


class LimitsSettings(_Section):
    max_body_bytes: Annotated[PositiveInt, BeforeValidator(_reject_boolean)]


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


@final
class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GATEWAY_",
        env_nested_delimiter="__",
        extra="forbid",
        hide_input_in_errors=True,
    )

    profile: Profile
    http: HttpSettings
    security: SecuritySettings
    proxy: ProxySettings
    limits: LimitsSettings
    logging: LoggingSettings = Field(default_factory=LoggingSettings)

    @classmethod
    def settings_customise_sources(cls, settings_cls, env_settings, **_) -> tuple[PydanticBaseSettingsSource, ...]:
        profile = os.environ.get("APP_PROFILE", "local")
        if profile not in get_args(Profile):
            raise ValueError("APP_PROFILE must be local, test, or prod")
        return cls._sources(profile, env_settings)

    @classmethod
    def _sources(cls, profile: Profile, *overrides: PydanticBaseSettingsSource) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            InitSettingsSource(cls, {"profile": profile}),
            *overrides,
            _yaml_source(cls, f"application-{profile}.yaml"),
            _yaml_source(cls, "application.yaml"),
        )

    @model_validator(mode="after")
    def validate_profile(self) -> Self:
        endpoints = {
            "proxy.server_url": self.proxy.server_url,
            "security.cas_url": self.security.cas_url,
            "security.opa_url": self.security.opa_url,
        }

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


def load_local_settings() -> Settings:
    return Settings(_build_sources=(Settings._sources("local"), {}))


def load_settings() -> Settings:
    try:
        return Settings()
    except SettingsError:
        raise ValueError("Invalid GATEWAY_ environment settings") from None
