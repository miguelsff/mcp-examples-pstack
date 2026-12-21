"""Foundry simulado para el Host y el generador de resúmenes del Server."""
import os
from pathlib import Path

import yaml
from pydantic import Field

from cas.models import Input, Text


class SummaryRequest(Input):
    prompt: Text
    choices: list[Text] = Field(min_length=2, max_length=2)

    def answer(self):
        return {"summary": self.choices[0]}


def load_scenarios():
    path = Path(os.getenv("FRAUD_SCENARIOS_FILE", Path(__file__).with_name("scenarios.yaml")))
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError):
        raise ValueError("No se pudo leer el YAML de escenarios de Foundry") from None
