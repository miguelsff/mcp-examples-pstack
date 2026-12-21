import argparse
import json
import os
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from secrets import token_urlsafe
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))
from verify_host import host_stack
import isolated_stack
from isolated_stack import _start


def start_with_edge_mocks(stack, directory, app, args, reservation, env):
    if app == "mocks":
        args = [str(Path(__file__).resolve().with_name("edge_mocks.py"))]
    _start(stack, directory, app, args, reservation, env)


def main():
    parser = argparse.ArgumentParser(description="Prueba local de la pantalla de atención.")
    parser.add_argument("--screenshots", type=Path, help="Carpeta de capturas fuera del repositorio")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--scenarios", action="store_true", help="Probar el inicio por texto y por botón")
    mode.add_argument("--edge-cases", action="store_true", help="Pagos inconclusos y sesión corta")
    mode.add_argument("--bench", action="store_true", help="Medir 30 ingresos del asesor")
    mode.add_argument("--preview", action="store_true", help="Abrir la demo hasta cerrar Chromium")
    args = parser.parse_args()
    env = {k: v for k, v in os.environ.items() if not k.startswith("FRAUD_")}
    env["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"] = "1"
    env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / "AppData/Local/ms-playwright"))
    entry = Path(__file__).with_name("browser.cjs")
    setup = patch.object(isolated_stack, "_start", start_with_edge_mocks) if args.edge_cases else nullcontext()
    customers = (token_urlsafe(), token_urlsafe()) if args.preview or args.scenarios else None
    scenarios = Path(__file__).with_name("scenarios.yaml") if args.scenarios else None
    with setup, host_stack(customers=customers, scenarios=scenarios) as (origin, _, _, password):
        options = {
            "origin": origin, "password": customers[0] if customers else password, "bench": args.bench,
            "preview": args.preview, "edgeCases": args.edge_cases,
            "scenarios": args.scenarios,
            "screenshots": str(args.screenshots.resolve()) if args.screenshots else None,
        }
        result = subprocess.run(
            ["node", str(entry)], input=json.dumps(options).encode("utf8"), env=env,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode:
            raise SystemExit("No se completó la verificación de la pantalla.")


if __name__ == "__main__":
    main()
