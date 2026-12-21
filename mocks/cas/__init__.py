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


Role = Literal["advisor", "customer_claims", "customer_read"]
Purpose = Literal["channel", "session", "confirmation"]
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
    claim_id: Text | None = None
    approval_ref: Text | None = None
    transaction_id: Text | None = None
    amount: Text | None = None
    currency: Text | None = None

    def binding(self) -> dict:
        return self.model_dump(include={"claim_id", "transaction_id", "amount", "currency"})


@dataclass
class Approval:
    binding: dict
    expires: int
    used: bool = False


@dataclass
class Session:
    account: Assignment
    role: Role
    expires: int
    scopes: frozenset[str]
    application: Application
    consents: dict[str, tuple[Pair, int]] = field(default_factory=dict)
    approvals: dict[str, Approval] = field(default_factory=dict)

    @property
    def subject(self) -> str:
        return self.account.advisor if self.role == "advisor" else self.account.customer

    def check_consent(self, ref: str | None, pair: Pair | None) -> int:
        consent = self.consents.get(ref) if ref else None
        if not consent or not pair or consent[0].ids != pair.ids or consent[1] <= time():
            raise Failure("consent_required")
        return consent[1]

    def approval(self, token: Token) -> Approval:
        grant = self.approvals.get(token.approval_ref) if token.approval_ref else None
        if not grant or grant.expires <= time() or grant.binding != token.binding():
            raise Failure()
        return grant


class Authority:
    def __init__(self, account: Assignment, port: int):
        self.origin = f"http://127.0.0.1:{port}"
        self.issuer = self.origin + "/cas"
        self.audience = os.getenv("FRAUD_MCP_AUDIENCE", "http://127.0.0.1:8100/tools")
        self.channel = self.origin + "/channel"
        self.inspector_ttl = int(os.getenv("FRAUD_INSPECTOR_TTL_SECONDS", "120"))
        if not 1 <= self.inspector_ttl <= 120:
            raise RuntimeError("FRAUD_INSPECTOR_TTL_SECONDS debe estar entre 1 y 120")
        self._profiles: dict[str, tuple[Assignment, Role, bytes]] = {}
        if (os.getenv("APP_PROFILE") == "test" and "FRAUD_ADVISOR_PASSWORD" in os.environ
                and not any(f"FRAUD_CUSTOMER_{c}_PASSWORD" in os.environ for c in "AB")):
            # Sólo las regresiones del extorno usan un asesor, nunca la demo de clientes.
            self._profiles["asesor"] = account, "advisor", required("FRAUD_ADVISOR_PASSWORD").encode()
        else:
            a, b = (required(f"FRAUD_CUSTOMER_{c}_PASSWORD").encode() for c in "AB")
            if a == b:
                raise RuntimeError("Cada cliente requiere una contraseña distinta")
            self._profiles["cliente-a"] = ASSIGNMENTS["A01"], "customer_claims", a
            self._profiles["cliente-b"] = ASSIGNMENTS["A02"], "customer_read", b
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
            jti=token_urlsafe(), sid=sid, sub=session.subject, role=session.role,
            application=session.application,
            attention_id=session.account.attention, scope=scope, purpose=purpose, **fields,
        )
        signed = jwt.encode(token.model_dump(exclude_none=True), self._key, algorithm="RS256")
        return {"access_token": signed, "token_type": "Bearer", "expires_in": expires - now}

    @property
    def advisor_regression(self) -> bool:
        return "asesor" in self._profiles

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
            if rule.purpose == "session" and rule.allows(role, application)
        })
        session = Session(account, role, expires, scopes, application)
        with self._lock:
            now = int(time())
            self._sessions = {sid: s for sid, s in self._sessions.items() if s.expires > now}
            self._sessions[sid] = session
            if role == "advisor" or application == "inspector":
                return self.mcp_token(sid, session, expires)
            response = self.issue(session, sid, "mcp:exchange", "channel", expires, audience=self.channel)
            return {**response, "customer_id": session.subject, "attention_id": account.attention, "sid": sid}

    def mcp_token(self, sid: str, session: Session, expires: int) -> dict:
        response = self.issue(session, sid, " ".join(sorted(session.scopes)), "session", expires)
        actor = {"advisor_id": session.subject} if session.role == "advisor" else {
            "customer_id": session.subject, "sid": sid,
        }
        return {**response, **actor, "attention_id": session.account.attention}

    def logout(self, token: Token) -> None:
        del self._sessions[token.sid]

    @contextmanager
    def access(self, bearer: str, scope: str | None = None, tool: str | None = None, *, channel=False):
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
            require(token.sub == session.subject)
            require(token.attention_id == session.account.attention)
            if token.purpose == "confirmation":
                session.approval(token)
            if channel:
                require(token.scope == "mcp:exchange" and token.tool is None)
            elif scope:
                rule = opa.permissions().get(token.tool)
                require(token.scope == scope and (tool is None or token.tool == tool))
                require(rule is not None and rule.purpose == token.purpose and scope in rule.delegated)
            else:
                require(token.tool is None)
                if token.purpose == "confirmation":
                    require(token.scope == "transactions:reverse")
                else:
                    require(set(token.scope.split()) == session.scopes)
            yield token, session
