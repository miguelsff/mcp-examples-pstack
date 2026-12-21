import os
from dataclasses import dataclass, field
from pathlib import Path
from secrets import compare_digest
from typing import Annotated, Literal

import jwt
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.datastructures import Headers

from mcp_server.shared.errors import Failure as Failure

Text = Annotated[str, Field(min_length=1)]


class Claims(BaseModel):
    model_config = ConfigDict(strict=True, hide_input_in_errors=True)
    sub: Text
    sid: Text
    role: Literal["advisor", "customer_claims", "customer_read"]
    iat: int
    exp: int
    jti: Text

    def permits(self, scope: str) -> bool:
        return False


class Session(Claims):
    purpose: Literal["session"]
    scope: Text

    def permits(self, scope: str) -> bool:
        return scope in self.scope.split()


@dataclass(frozen=True)
class Identity:
    claims: Claims
    attention_id: str
    bearer: str = field(repr=False)
    consent: str | None = field(repr=False)

    @property
    def binding(self):
        return self.claims.sub, self.claims.sid, self.attention_id

    def permits(self, scope: str):
        return self.claims.permits(scope)


def _service_token(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"MCP Server: {name} is required")
    if not value.isascii() or not value.isprintable() or value.strip() != value:
        raise ValueError(f"MCP Server: invalid {name}")
    return value


@dataclass(frozen=True, repr=False)
class Credentials:
    key: RSAPublicKey
    audience: str
    gateway: str
    service: str
    session_type: type[Session] = Session
    confirmation_type: type[Claims] | None = None

    @classmethod
    def load(
        cls, *, env_prefix: str = "MCP", service_key: str = "MCP_SERVER_CAS_TOKEN",
        audience_key: str = "MCP_AUDIENCE",
        session_type: type[Session] = Session, confirmation_type: type[Claims] | None = None,
    ):
        file_key = f"{env_prefix}_PUBLIC_KEY_FILE"
        gateway_key = f"{env_prefix}_GATEWAY_SERVER_TOKEN"
        path = os.getenv(file_key)
        if not path or not path.strip():
            raise ValueError(f"MCP Server: {file_key} is required")
        try:
            content = Path(path).read_bytes()
        except (OSError, ValueError):
            raise ValueError(f"MCP Server: cannot read {file_key}") from None
        try:
            key = load_pem_public_key(content)
        except (ValueError, TypeError, UnsupportedAlgorithm):
            raise ValueError(f"MCP Server: invalid PEM in {file_key}") from None
        if not isinstance(key, RSAPublicKey):
            raise ValueError(f"MCP Server: {file_key} must contain an RSA public key")
        gateway = _service_token(gateway_key)
        service = _service_token(service_key)
        if gateway == service:
            raise ValueError(f"MCP Server: {gateway_key} and {service_key} must be different")
        audience = os.getenv(audience_key, "http://127.0.0.1:8100/tools")
        if not audience or not audience.isprintable() or audience != audience.strip():
            raise ValueError(f"MCP Server: invalid {audience_key}")
        return cls(key, audience, gateway, service, session_type, confirmation_type)

    def authenticate(self, headers: Headers, issuer: str) -> Identity:
        for name in ("authorization", "x-service-authorization", "x-attention-id",
                     "x-consent-ref", "mcp-session-id"):
            if len(headers.getlist(name)) > 1:
                raise Failure("invalid_credentials")
        service = headers.get("x-service-authorization", "")
        scheme, _, token = headers.get("authorization", "").partition(" ")
        if (
            not compare_digest(self.gateway.encode(), service.encode())
            or scheme.lower() != "bearer" or not token.isascii()
        ):
            raise Failure("invalid_credentials")
        try:
            data = jwt.decode(
                token, self.key, algorithms=["RS256"], audience=self.audience, issuer=issuer,
                options={"require": ["iat", "exp", "iss", "aud"], "strict_aud": True},
            )
            confirmation = data.get("purpose") == "confirmation"
            claims_type = self.confirmation_type if confirmation else self.session_type
            if claims_type is None:
                raise Failure("invalid_credentials")
            claims = claims_type.model_validate(data)
        except (jwt.InvalidTokenError, ValidationError, TypeError, ValueError, OverflowError):
            raise Failure("invalid_credentials") from None
        if not 0 < claims.exp - claims.iat <= (60 if confirmation else 900):
            raise Failure("invalid_credentials")
        attention = headers.get("x-attention-id", "")
        if not attention.strip() or data.get("attention_id", attention) != attention:
            raise Failure("forbidden")
        return Identity(claims, attention, token, headers.get("x-consent-ref"))
