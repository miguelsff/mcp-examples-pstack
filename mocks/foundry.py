"""Foundry simulado para el Host y el generador de resúmenes del Server."""
import os
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import FastAPI, Query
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


def register_foundry(app: FastAPI) -> None:
    scenarios = load_scenarios()

    @app.get("/foundry/scenarios")
    def conversation_scenarios(query: Annotated[Input, Query()]):
        return scenarios

    @app.post("/foundry/summary")
    def summarize(data: SummaryRequest):
        return data.answer()
