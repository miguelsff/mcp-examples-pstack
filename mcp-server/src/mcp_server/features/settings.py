from typing import Annotated, ClassVar

from pydantic import (
    BeforeValidator, Field, HttpUrl, PositiveInt, ValidationError, field_validator, model_validator,
)

from mcp_server.settings import Endpoint, Seconds, Settings, _reject_boolean, _Section


def validation_detail(section: str, exc: ValidationError) -> tuple[str, str]:
    error = exc.errors(include_input=False, include_url=False)[0]
    field = ".".join(map(str, (section, *error["loc"])))
    return field, error["msg"]


class FraudSettings(_Section):
    duplicate_window_seconds: Annotated[PositiveInt, BeforeValidator(_reject_boolean)] | None = None


class ClientsSettings(_Section):
    bank_url: Endpoint | None = None
    bank_timeout_seconds: Seconds | None = None
    payment_url: Endpoint | None = None
    payment_timeout_seconds: Seconds | None = None
    timeout_seconds: Seconds | None = None


class DemoSettings(Settings):
    required_by: ClassVar[dict[str, str]]
    fraud: FraudSettings = Field(default_factory=FraudSettings)
    clients: ClientsSettings = Field(default_factory=ClientsSettings)

    @model_validator(mode="before")
    @classmethod
    def active_sections(cls, data):
        values = dict(data)
        if "llm" not in cls.required_by:
            values.pop("llm", None)
        if "window" not in cls.required_by:
            values.pop("fraud", None)
        if not {"bank", "payment"} & cls.required_by.keys():
            values.pop("clients", None)
        elif isinstance(clients := values.get("clients"), dict):
            clients = clients.copy()
            for name in ("bank", "payment"):
                if name not in cls.required_by:
                    clients.pop(f"{name}_url", None)
                    clients.pop(f"{name}_timeout_seconds", None)
            values["clients"] = clients
        return values

    @field_validator("clients", "fraud", mode="wrap")
    @classmethod
    def identify_operation(cls, value, handler, info):
        try:
            return handler(value)
        except ValidationError as exc:
            field, reason = validation_detail(info.field_name, exc)
            if field.startswith("fraud"):
                resource = "window"
            elif field.startswith("clients.payment") or "bank" not in cls.required_by:
                resource = "payment"
            else:
                resource = "bank"
            owner = cls.required_by.get(resource, "MCP Server")
            raise ValueError(f"{owner}: {field}: {reason}") from None

    @property
    def timeout_seconds(self) -> float:
        return self.clients.timeout_seconds or super().timeout_seconds

    def endpoints(self) -> dict[str, HttpUrl]:
        endpoints = super().endpoints()
        if "window" in self.required_by and self.fraud.duplicate_window_seconds is None:
            raise ValueError(f"{self.required_by['window']}: fraud.duplicate_window_seconds is required")
        for name, url in (("bank", self.clients.bank_url), ("payment", self.clients.payment_url)):
            if name in self.required_by:
                tool = self.required_by[name]
                field = f"{tool}: clients.{name}_url"
                if url is None:
                    raise ValueError(f"{field} is required")
                if self.clients.timeout_seconds is None:
                    raise ValueError(f"{tool}: clients.timeout_seconds is required")
                endpoints[field] = url
        return endpoints
