import os
from dataclasses import dataclass, field
from pathlib import Path
from secrets import compare_digest
from typing import Literal

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from pydantic import BaseModel, ConfigDict, ValidationError
from starlette.datastructures import Headers

from mcp_server.shared.models.transaction import Credit, Currency, Text


class Failure(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class Claims(BaseModel):
    model_config = ConfigDict(strict=True, hide_input_in_errors=True)
    sub: Text
    sid: Text
    role: Literal["advisor"]
    iat: int
    exp: int
    jti: Text


class Session(Claims):
    purpose: Literal["session"]
    scope: Text


class Confirmation(Claims):
    purpose: Literal["confirmation"]
    scope: Literal["transactions:reverse"]
    attention_id: Text
    approval_ref: Text
    claim_id: Text
    transaction_id: Text
    amount: Credit
    currency: Currency


@dataclass(frozen=True)
class Identity:
    claims: Session | Confirmation
    attention_id: str
    bearer: str = field(repr=False)
    consent: str | None = field(repr=False)

    @property
    def binding(self):
        return self.claims.sub, self.claims.sid, self.attention_id

    def permits(self, scope: str):
        if isinstance(self.claims, Confirmation):
            return scope == self.claims.scope
        return scope != "transactions:reverse" and scope in self.claims.scope.split()


@dataclass(frozen=True, repr=False)
class Credentials:
    key: RSAPublicKey
    audience: str
    gateway: str
    mocks: str

    @classmethod
    def load(cls):
        key = load_pem_public_key(Path(os.environ["FRAUD_PUBLIC_KEY_FILE"]).read_bytes())
        gateway = os.environ["FRAUD_GATEWAY_SERVER_TOKEN"]
        mocks = os.environ["FRAUD_SERVER_MOCKS_TOKEN"]
        audience = os.getenv("FRAUD_MCP_AUDIENCE", "http://127.0.0.1:8100/tools")
        if not isinstance(key, RSAPublicKey) or not audience:
            raise ValueError("Se requiere la clave pública RSA de CAS y una audiencia MCP")
        if not gateway.strip() or not mocks.strip() or gateway == mocks:
            raise ValueError("Se requieren dos credenciales de servicio distintas")
        return cls(key, audience, gateway, mocks)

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
            claims = (Confirmation if confirmation else Session).model_validate(data)
        except (jwt.InvalidTokenError, ValidationError, TypeError, ValueError, OverflowError):
            raise Failure("invalid_credentials") from None
        if not 0 < claims.exp - claims.iat <= (60 if confirmation else 900):
            raise Failure("invalid_credentials")
        attention = headers.get("x-attention-id", "")
        if not attention.strip() or data.get("attention_id", attention) != attention:
            raise Failure("forbidden")
        return Identity(claims, attention, token, headers.get("x-consent-ref"))
