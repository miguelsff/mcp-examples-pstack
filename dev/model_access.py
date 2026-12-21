"""Entrega por proceso de la credencial solicitada por el componente local."""
import os
import re
import sys
from collections.abc import Callable
from contextlib import contextmanager
from importlib import import_module
from pathlib import Path
from typing import Literal


@contextmanager
def settings_module(component: Literal["host", "server", "gateway"]):
    source = Path(__file__).resolve().parents[1] / f"mcp-{component}" / "src"
    sys.path.append(str(source))
    try:
        yield import_module(f"mcp_{component}.settings")
    except ValueError as error:
        raise RuntimeError(f"Configuración local de mcp-{component} inválida. {error}") from None
    finally:
        sys.path.pop()


def model_environment(
    component: Literal["host", "server"], credential: Callable[[str], str | None] = os.getenv,
) -> dict[str, str]:
    with settings_module(component) as settings:
        variable = settings.local_model_credential()

    env = {}
    directory = f"{component.upper()}_CONFIG_DIR"
    if directory in os.environ:
        env[directory] = os.environ[directory]
    if variable is None:
        return env

    value = credential(variable) or ""
    if not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", value) or "..." in value:
        raise RuntimeError(f"Define una credencial completa en {variable} para iniciar mcp-{component}.")
    if variable == f"{component.upper()}_OPENAI_API_KEY":
        provider = "OpenAI"
        env["OPENAI_API_KEY"] = value
    else:
        provider = "Foundry"
        env[variable] = value
    print(f"mcp-{component} tiene configurado {provider}. Las llamadas pueden generar cargos.", file=sys.stderr)
    return env
