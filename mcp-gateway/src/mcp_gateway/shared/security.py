import os
import re
from dataclasses import dataclass
from hmac import compare_digest
from pathlib import Path
from typing import Annotated, Literal

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError


Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]


class Identity(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True)
    application: Literal["host", "inspector"] = "host"
    sub: Text
    sid: Text
    jti: Text
    role: Literal["advisor", "customer_claims", "customer_read"]
    purpose: Literal["session", "confirmation"]
    scope: Text
    iat: int
    exp: int
    attention_id: Text | None = None


class Confirmation(Identity):
    purpose: Literal["confirmation"]
    scope: Literal["transactions:reverse"]
    attention_id: Text
    approval_ref: Text
    claim_id: Text
    transaction_id: Text
    amount: Annotated[str, StringConstraints(pattern=r"^(?:[1-9][0-9]*\.[0-9]{2}|0\.(?:0[1-9]|[1-9][0-9]))$")]
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


@dataclass(frozen=True, repr=False)
class Credentials:
    key: RSAPublicKey
    audience: str
    host: str
    server: str
    mocks: str

    @classmethod
    def load(cls):
        key = load_pem_public_key(Path(os.environ["FRAUD_PUBLIC_KEY_FILE"]).read_bytes())
        if not isinstance(key, RSAPublicKey):
            raise ValueError("La clave pública de CAS debe ser RSA")
        tokens = [os.environ[name] for name in (
            "FRAUD_HOST_GATEWAY_TOKEN", "FRAUD_GATEWAY_SERVER_TOKEN", "FRAUD_GATEWAY_MOCKS_TOKEN"
        )]
        if len(set(tokens)) != 3 or not all(re.fullmatch(r"[!-~]+", t) for t in tokens):
            raise ValueError("Se requieren tres credenciales de servicio independientes")
        audience = os.getenv("FRAUD_MCP_AUDIENCE", "http://127.0.0.1:8100/tools")
        if not audience.strip():
            raise ValueError("Falta la audiencia MCP")
        return cls(key, audience, *tokens)

    def authenticate(self, request: Request, issuer: str, *, local: bool) -> tuple[Identity, str]:
        headers = request.headers
        for name in (
            "origin", "authorization", "x-service-authorization", "x-attention-id",
            "x-consent-ref", "mcp-session-id", "mcp-protocol-version", "last-event-id",
            "content-type", "content-length", "accept",
        ):
            if name in headers and (
                len(headers.getlist(name)) != 1 or not re.fullmatch(r"[ -~]+", headers[name])
            ):
                raise HTTPException(400, "invalid_header")
        if headers.get("origin") not in (None, "http://127.0.0.1:8000"):
            raise HTTPException(403, "forbidden")
        scheme, _, token = headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(401, "invalid_credentials")
        try:
            payload = jwt.decode(
                token, self.key, algorithms=["RS256"], audience=self.audience, issuer=issuer,
                options={"strict_aud": True, "require": ["iat", "exp", "iss", "aud"]},
            )
            model = Confirmation if payload.get("purpose") == "confirmation" else Identity
            identity = model.model_validate(payload)
        except (jwt.PyJWTError, ValidationError, ValueError, TypeError, OverflowError, RecursionError):
            raise HTTPException(401, "invalid_credentials") from None
        lifetime = 60 if isinstance(identity, Confirmation) else 900
        attention = headers.get("x-attention-id", "")
        if identity.application == "inspector":
            if (not local or "x-service-authorization" in headers or not identity.attention_id
                    or identity.purpose != "session" or identity.role == "advisor"):
                raise HTTPException(401, "invalid_credentials")
            lifetime = 120
            attention = attention or identity.attention_id
        elif not compare_digest(headers.get("x-service-authorization", ""), self.host):
            raise HTTPException(401, "invalid_credentials")
        if not 0 < identity.exp - identity.iat <= lifetime:
            raise HTTPException(401, "invalid_credentials")
        if not re.fullmatch(r"[!-~]+", attention) or identity.attention_id not in (None, attention):
            raise HTTPException(403, "forbidden")
        return identity, attention
