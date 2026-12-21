"""Foundry simulado: propuestas de lectura, nunca resultados de las herramientas."""
import os
from pathlib import Path

import yaml


def load_scenarios():
    path = Path(os.getenv("FRAUD_SCENARIOS_FILE", Path(__file__).with_name("scenarios.yaml")))
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError):
        raise ValueError("No se pudo leer el YAML de escenarios de Foundry") from None
