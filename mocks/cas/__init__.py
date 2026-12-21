import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from hmac import compare_digest
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from time import time
from typing import Literal

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from pydantic import ValidationError

import opa
from .models import ASSIGNMENTS, Assignment, Failure, Input, Login, Pair, Text, require


def required(name: str) -> str:
    value = os.getenv(name)
    if not value or not value.strip():
        raise RuntimeError(f"Falta {name}")
    return value


def invalid() -> Failure:
    return Failure("invalid_credentials", 401)


Role = Literal["customer_claims", "customer_read"]
Purpose = Literal["channel", "session"]
Application = Literal["host", "inspector"]


class Token(Input):
    application: Application = "host"
    iss: Text
    aud: Text
    iat: int
    exp: int
    jti: Text
    sid: Text
    role: Role
    sub: Text
    attention_id: Text
    purpose: Purpose
    scope: Text
    tool: Text | None = None
    pair: Pair | None = None
    consent_ref: Text | None = None


@dataclass
class Session:
    account: Assignment
    role: Role
    expires: int
    scopes: frozenset[str]
    application: Application
    consents: dict[str, tuple[Pair, int]] = field(default_factory=dict)

    def token_response(self, sid: str, token: dict) -> dict:
        return {**token, "customer_id": self.account.customer, "attention_id": self.account.attention, "sid": sid}

    def check_consent(self, ref: str | None, pair: Pair | None) -> int:
        consent = self.consents.get(ref) if ref else None
        if not consent or not pair or consent[0].ids != pair.ids or consent[1] <= time():
            raise Failure("consent_required")
        return consent[1]


class Authority:
    def __init__(self, port: int):
        self.origin = f"http://127.0.0.1:{port}"
        self.issuer = self.origin + "/cas"
        self.audience = os.getenv("FRAUD_MCP_AUDIENCE", "http://127.0.0.1:8100/tools")
        self.channel = self.origin + "/channel"
        self.inspector_ttl = int(os.getenv("FRAUD_INSPECTOR_TTL_SECONDS", "120"))
        if not 1 <= self.inspector_ttl <= 120:
            raise RuntimeError("FRAUD_INSPECTOR_TTL_SECONDS debe estar entre 1 y 120")
        self._profiles: dict[str, tuple[Assignment, Role, bytes]] = {}
        a, b = (required(f"FRAUD_CUSTOMER_{c}_PASSWORD").encode() for c in "AB")
        if a == b:
            raise RuntimeError("Cada cliente requiere una contraseña distinta")
        self._profiles["cliente-a"] = ASSIGNMENTS["cliente-a"], "customer_claims", a
        self._profiles["cliente-b"] = ASSIGNMENTS["cliente-b"], "customer_read", b
        self._services = {
            name: required(f"FRAUD_{name.upper()}_MOCKS_TOKEN").encode()
            for name in ("host", "gateway", "server")
        }
        if len(set(self._services.values())) != 3:
            raise RuntimeError("Cada servicio requiere una credencial distinta")
        key = load_pem_private_key(Path(required("FRAUD_PRIVATE_KEY_FILE")).read_bytes(), None)
        if not isinstance(key, RSAPrivateKey) or key.key_size < 2048:
            raise RuntimeError("Se requiere una clave RSA de al menos 2048 bits")
        self._key = key
        self._sessions: dict[str, Session] = {}
        self._lock = Lock()

    def service(self, credential: str, callers: tuple[str, ...]) -> str:
        for name, secret in self._services.items():
            if compare_digest(secret, credential.encode()):
                require(name in callers)
                return name
        raise invalid()

    def issue(self, session: Session, sid: str, scope: str, purpose: Purpose, expires: int, **fields) -> dict:
        now = int(time())
        if expires <= now:
            raise invalid()
        token = Token(
            iss=self.issuer, aud=fields.pop("audience", self.audience), iat=now, exp=expires,
            jti=token_urlsafe(), sid=sid, sub=session.account.customer, role=session.role,
            application=session.application,
            attention_id=session.account.attention, scope=scope, purpose=purpose, **fields,
        )
        signed = jwt.encode(token.model_dump(exclude_none=True), self._key, algorithm="RS256")
        return {"access_token": signed, "token_type": "Bearer", "expires_in": expires - now}

    def login(self, data: Login, application: Application = "host") -> dict:
        profile = self._profiles.get(data.username)
        if not profile:
            raise invalid()
        account, role, password = profile
        if not compare_digest(password, data.password.encode()):
            raise invalid()
        sid = token_urlsafe()
        expires = int(time()) + (self.inspector_ttl if application == "inspector" else 900)
        scopes = frozenset({"tools:list"} | {
            rule.scope for rule in opa.permissions().values()
            if rule.allows(role, application)
        })
        session = Session(account, role, expires, scopes, application)
        with self._lock:
            now = int(time())
            self._sessions = {sid: s for sid, s in self._sessions.items() if s.expires > now}
            self._sessions[sid] = session
            if application == "inspector":
                return self.mcp_token(sid, session, expires)
            response = self.issue(session, sid, "mcp:exchange", "channel", expires, audience=self.channel)
            return session.token_response(sid, response)

    def mcp_token(self, sid: str, session: Session, expires: int) -> dict:
        response = self.issue(session, sid, " ".join(sorted(session.scopes)), "session", expires)
        return session.token_response(sid, response)

    def logout(self, token: Token) -> None:
        del self._sessions[token.sid]

    @contextmanager
    def access(self, bearer: str, scope: str | None = None, *, channel=False):
        audience = self.origin + "/" + scope.split(":")[0] if scope else self.audience
        if channel:
            audience = self.channel
        scheme, _, value = bearer.partition(" ")
        if scheme.lower() != "bearer" or not value:
            raise invalid()
        try:
            token = Token.model_validate(jwt.decode(
                value, self._key.public_key(), algorithms=["RS256"], audience=audience,
                issuer=self.issuer, options={"strict_aud": True, "require": ["exp", "iat"]},
            ))
        except (jwt.InvalidTokenError, ValidationError, TypeError, ValueError, OverflowError):
            raise invalid() from None

        # El cierre de sesión y la escritura bancaria comparten esta sección crítica.
        with self._lock:
            session = self._sessions.get(token.sid)
            if not session or not time() < token.exp <= session.expires:
                raise invalid()
            if (session.application != token.application or session.role != token.role
                    or channel != (token.purpose == "channel")):
                raise invalid()
            require(token.sub == session.account.customer)
            require(token.attention_id == session.account.attention)
            if channel:
                require(token.scope == "mcp:exchange" and token.tool is None)
            elif scope:
                rule = opa.permissions().get(token.tool)
                require(token.scope == scope)
                require(rule is not None and scope in rule.delegated)
            else:
                require(token.tool is None)
                require(set(token.scope.split()) == session.scopes)
            yield token, session
