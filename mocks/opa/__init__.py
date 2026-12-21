from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import yaml
from pydantic import BaseModel, ConfigDict

from cas.models import Assignment, Decision, Failure, Operation, Text, require

if TYPE_CHECKING:
    from bank import Ledger
    from cas import Token


class Permission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Text
    roles: tuple[Text, ...]
    applications: tuple[Text, ...]
    environments: tuple[Text, ...]
    delegated: tuple[Text, ...] = ()
    resource: Literal["pair"] | None = None

    def allows(self, role: str, application: str) -> bool:
        return (
            role in self.roles
            and application in self.applications
            and os.getenv("APP_PROFILE", "local") in self.environments
        )


class Permissions(BaseModel):
    tools: dict[Text, Permission]


def permissions() -> dict[str, Permission]:
    path = Path(os.getenv("OPA_POLICY_FILE", str(Path(__file__).with_name("access.yaml"))))
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return Permissions.model_validate(data).tools
    except (OSError, ValueError, yaml.YAMLError):
        return {}


def authorize(
    data: Operation, token: Token, account: Assignment, bank: Ledger | None, consent: str | None
) -> Permission:
    rule = permissions().get(data.tool)
    if not rule or data.attention_id != account.attention:
        raise Failure()
    if isinstance(data, Decision):
        require(data.application == token.application)
    require(rule.allows(token.role, token.application))
    require(token.purpose == "session" and rule.scope in token.scope.split())
    if isinstance(data, Decision) and data.action == "list":
        require("tools:list" in token.scope.split())
        require(consent is None and data.pair is None)
        return rule
    require((data.pair is not None) == (rule.resource == "pair"))
    if data.pair:
        require(bank is not None and bank.owns(account, data.pair))
    if data.tool != "create_claim":
        require(consent is None)
    return rule
