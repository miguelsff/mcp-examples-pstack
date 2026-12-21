import re
from typing import Annotated, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from mcp_host.shared.errors import Failure


def _fits_chat(phrase: str) -> str:
    # Tanto maxlength como String.length en el navegador cuentan unidades UTF-16.
    if len(phrase.encode("utf-16-le")) // 2 > 500:
        raise ValueError("La frase supera el límite del chat")
    return phrase


Phrase = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), AfterValidator(_fits_chat)]


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


def _contains_marker(value: object) -> bool:
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str) and "${" in item:
            return True
        if isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, dict):
            pending.extend(item)
            pending.extend(item.values())
    return False


class Step(_Strict):
    name: str = Field(min_length=1)
    arguments: dict[str, object] = Field(default_factory=dict)

    def resolve(self, results: dict[str, dict]) -> dict:
        arguments = {}
        for key, value in self.arguments.items():
            if "${" in key:
                raise Failure("upstream_unavailable")
            # Solo se evalúa el valor declarado; los resultados MCP nunca son expresiones.
            if _contains_marker(value):
                if not isinstance(value, str):
                    raise Failure("upstream_unavailable")
                match = re.fullmatch(r"\$\{([\w-]+)\.([\w-]+)\}", value)
                if not match:
                    raise Failure("upstream_unavailable")
                try:
                    value = results[match[1]][match[2]]
                except KeyError:
                    raise Failure("upstream_unavailable") from None
            arguments[key] = value
        return arguments


class Scenario(_Strict):
    name: str = Field(min_length=1)
    messages: list[Phrase] = Field(min_length=1)
    tools: list[Step] = Field(min_length=1)

    @model_validator(mode="after")
    def distinct_steps(self) -> Self:
        if len({step.name for step in self.tools}) != len(self.tools):
            raise ValueError("Cada herramienta debe identificar un solo paso")
        return self


class Scenarios(_Strict):
    scenarios: list[Scenario] = Field(min_length=1)

    @model_validator(mode="after")
    def distinct_scenarios(self) -> Self:
        if (len({scenario.name for scenario in self.scenarios}) != len(self.scenarios)
                or len(set(self.messages)) != len(self.messages)):
            raise ValueError("Los nombres y las frases de inicio deben ser únicos")
        return self

    @property
    def messages(self) -> list[str]:
        return [phrase for scenario in self.scenarios for phrase in scenario.messages]

    def find(self, text: str) -> Scenario | None:
        return next((scenario for scenario in self.scenarios if text.strip() in scenario.messages), None)
