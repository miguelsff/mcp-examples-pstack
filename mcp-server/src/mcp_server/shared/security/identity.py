import os
from dataclasses import dataclass, field
from pathlib import Path
from secrets import compare_digest
from typing import Annotated, Literal

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.datastructures import Headers

Text = Annotated[str, Field(min_length=1)]


class Failure(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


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
        key = load_pem_public_key(Path(os.environ[f"{env_prefix}_PUBLIC_KEY_FILE"]).read_bytes())
        gateway = os.environ[f"{env_prefix}_GATEWAY_SERVER_TOKEN"]
        service = os.environ[service_key]
        audience = os.getenv(audience_key, "http://127.0.0.1:8100/tools")
        if not isinstance(key, RSAPublicKey) or not audience:
            raise ValueError("Se requiere la clave pública RSA de CAS y una audiencia MCP")
        if not gateway.strip() or not service.strip() or gateway == service:
            raise ValueError("Se requieren dos credenciales de servicio distintas")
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
