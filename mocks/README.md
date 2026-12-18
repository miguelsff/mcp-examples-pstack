# Mocks compartidos

Tres APIs sintéticas para desarrollo. Este proyecto tiene su propio `pyproject.toml`, `uv.lock` y entorno; los componentes productivos no lo importan.

## Interface

| Simulador | Endpoint | Default |
| --- | --- | --- |
| Cuentas | `GET /customers/{customer_id}/accounts/` | 8001 |
| Cuentas | `GET /accounts/{account_id}/balance` | 8001 |
| Cuentas | `GET /accounts/{account_id}/transaction` | 8001 |
| Tarjetas | `GET /customers/{customer_id}/cards/` | 8002 |
| Tarjetas | `GET /cards/{card_id}` | 8002 |
| Tarjetas | `GET /cards/{card_id}/status` | 8002 |
| Tarjetas | `GET /cards/{card_id}/transaction` | 8002 |
| Foundry | `POST /v1/chat/completions` | 8003 |

Los endpoints de movimientos aceptan filtros opcionales date_from/date_to sobre fechas sin zona de los datos sintéticos. El mock Foundry solo expone Chat Completions; genera un resumen de texto y no implementa tool calling, streaming ni embeddings.

## Instalación y arranque

Desde este directorio:

```powershell
uv sync --locked
uv run --locked python run_mocks.py
```

Opciones:

```powershell
uv run --locked python run_mocks.py --help
uv run --locked python run_mocks.py --accounts-port 8101 --cards-port 8102 --llm-port 8103
```

Para otros puertos, actualizar las URLs en la configuración del servidor. Ctrl+C cancela el grupo de tres servidores. Cada módulo también puede iniciarse con Uvicorn desde este entorno.

El wrapper antiguo `mcp-server-example/scripts/run_mocks.py` delega aquí mediante uv; no utiliza el entorno del servidor para importar FastAPI.

## Invariants

Cuentas, tarjetas y movimientos se leen de `data/` usando rutas relativas al módulo. Los IDs y resultados son sintéticos; no se requiere Azure ni autenticación. No hay escrituras ni estado bancario persistente. Cada request vuelve a leer los archivos de datos.

## Side Effects

Abre tres puertos HTTP locales. No hace llamadas a APIs reales. El mock LLM refleja en su texto la información recibida, por lo que debe usarse con datos sintéticos.

## Verification

La CLI y las funciones de cuentas, tarjetas y Chat Completions se comprobaron directamente. El flujo HTTP completo está definido en `mcp-client-example/tests/integration/test_server_compatibility.py` y requiere instalar este proyecto, servidor y cliente.

Los tests unitarios de esos componentes usan fakes propios y no importan estos módulos. La evidencia y la limitación de TCP del entorno están en [VALIDACION_ADOPCION_MCP.md](../docs/VALIDACION_ADOPCION_MCP.md).
