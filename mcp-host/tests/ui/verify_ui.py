import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from secrets import token_urlsafe

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))
from verify_host import host_stack


def main():
    parser = argparse.ArgumentParser(description="Prueba local de la pantalla de atención.")
    parser.add_argument("--screenshots", type=Path, help="Carpeta de capturas fuera del repositorio")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--scenarios", action="store_true", help="Probar el inicio por texto y por botón")
    mode.add_argument("--gateway-limit", action="store_true", help="Ver un rechazo por tamaño en el panel")
    mode.add_argument("--preview", action="store_true", help="Abrir la demo hasta cerrar Chromium")
    args = parser.parse_args()
    env = {k: v for k, v in os.environ.items() if not k.startswith("FRAUD_")}
    env["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"] = "1"
    env.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / "AppData/Local/ms-playwright"))
    entry = Path(__file__).with_name("browser.cjs")
    customers = (token_urlsafe(), token_urlsafe())
    scenarios = Path(__file__).with_name("scenarios.yaml") if args.scenarios else None
    limit = 400 if args.gateway_limit else None
    with host_stack(customers=customers, scenarios=scenarios, gateway_body_limit=limit) as origin:
        options = {
            "origin": origin, "password": customers[0], "readPassword": customers[1],
            "preview": args.preview,
            "scenarios": args.scenarios,
            "testGatewayRejection": args.gateway_limit,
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
