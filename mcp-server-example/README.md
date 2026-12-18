# mcp-server-example

Servidor MCP bancario con `mcp 2.3.0` y transporte Streamable HTTP. El dominio mantiene dataclasses, Decimal y puertos Protocol.

## Interface

`create_server(settings=None, *, container=None)`, en [server.py](src/mcp_server/infrastructure/mcp/server.py), registra las siete tools y devuelve una instancia nueva. No abre clientes. El lifespan construye el contenedor con `await build_container(settings)`, lo entrega a las tools mediante Context y cierra sus recursos.

| Tool | Entradas | Resultado structuredContent |
| --- | --- | --- |
| `get_customer_accounts` | `customer_id` | `{"result": [AccountDTO, ...]}` |
| `get_account_balance` | `account_id` | Objeto BalanceDTO. |
| `get_account_transactions` | `account_id`, `date_from`/`date_to` opcionales | `{"result": [MovementDTO, ...]}` |
| `get_customer_cards` | `customer_id` | `{"result": [CardDTO, ...]}` |
| `get_card_status` | `card_id` | `{"result": "activa"}`, u otro estado. |
| `calculate_installment` | `capital` y `tasa` como strings, `plazo` entero | `{"result": "94.56"}` para 1000, 0.02 y 12. |
| `summarize_transactions` | Lista `movements` | `{"result": "texto"}`. |

Las anotaciones describen lectura, ausencia de destrucción e interacción externa. Solo el cálculo tiene `openWorldHint=false`. No son controles de permisos ni instrucciones de reintento.

| Carpeta | Contrato |
| --- | --- |
| `domain/` | Entidades, invariantes monetarias, errores y puertos. |
| `application/` | Reglas y casos de uso sin SDKs. |
| `infrastructure/clients/` | HTTP/LLM, validación de respuestas y traducción de fallos. |
| `infrastructure/bootstrap.py` | Propiedad y cierre de clientes mediante AsyncExitStack. |
| `infrastructure/mcp/` | Adaptación MCP, errores públicos y tools tipadas. |

## Instalación y configuración

Desde este directorio:

```powershell
uv sync --locked --extra dev
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Settings lee el `.env` del directorio actual. Las variables de proceso tienen prioridad. `.env` se excluye de Git; las claves de ejemplo son ficticias.

| Variable | Default |
| --- | --- |
| `MCP_ACCOUNTS_API_BASE_URL` | `http://127.0.0.1:8001` |
| `MCP_CARDS_API_BASE_URL` | `http://127.0.0.1:8002` |
| `MCP_LLM_BASE_URL` | `http://127.0.0.1:8003/v1` |
| `MCP_LLM_API_KEY` | `local-dev`; SecretStr. |
| `MCP_LLM_MODEL` | `mock-gpt` |
| `MCP_HTTP_TIMEOUT_SECONDS` | `10.0`; positivo y finito. |
| `MCP_LLM_TIMEOUT_SECONDS` | `30.0`; positivo y finito. |
| `MCP_SERVER_NAME` | `mcp-server-example` |
| `MCP_HOST` | `127.0.0.1` |
| `MCP_PORT` | `8000`; 1 a 65535. |

Las URLs deben ser HTTP/HTTPS sin credenciales incrustadas. Para APIs reales también se necesita diseñar su identidad y autorización; este perfil local no las implementa.

Con los [mocks compartidos](../mocks/README.md) activos:

```powershell
uv run --locked scripts/run_server.py
```

El launcher abre `http://127.0.0.1:8000/mcp`. La [demo del cliente](../mcp-client-example/README.md) se ejecuta en otra terminal.

## Invariants

- No hay contenedores ni conexiones construidos al importar. Un contenedor inyectado pertenece al llamador: éste debe cerrarlo.
- Los cierres propios incluyen cuentas, tarjetas, AsyncOpenAI y su wrapper. Un fallo parcial o de cierre no impide intentar los otros cierres.
- Los IDs no pueden estar vacíos. Las fechas de filtro aceptan ISO extendido sin zona, como `2026-01-01` o `2026-01-01T10:30:00`; se rechazan Z, offsets, fechas inválidas y rangos invertidos antes del proveedor.
- El cálculo usa Decimal, capital positivo, tasa por periodo no negativa y plazo entero positivo. Se rechazan NaN, infinitos y errores de precisión.
- El resumen admite hasta 100 movimientos, 500 caracteres por descripción y 65 536 bytes JSON UTF-8 normalizado. Rechaza exceso sin truncar. Estas restricciones de entrada no limitan las respuestas de consultas.
- Una lista vacía devuelve `No hay movimientos en el periodo consultado.` sin llamar al LLM.
- Las salidas conservan importes y fechas como strings. El contrato está en [tools.v1.json](../contracts/tools.v1.json).

## Side Effects

Cuentas y tarjetas usan GET con timeout; no se añadieron reintentos. El resumen envía movimientos como datos JSON a Chat Completions. El contenedor construye AsyncOpenAI con timeout explícito y `max_retries=0` y lo inyecta en Agent Framework. Las descripciones se tratan como datos no confiables en el prompt del resumen.

Los fallos de tools tienen `isError=true`, sin structuredContent, y un único bloque de texto JSON:

```json
{"error":{"code":"INVALID_ARGUMENT","message":"Argumentos inválidos para la herramienta."}}
```

| Código | Situación |
| --- | --- |
| `INVALID_ARGUMENT` | Validación del SDK, regla de entrada o exceso del resumen. |
| `NOT_FOUND` | Tool no registrada o recurso inexistente. |
| `UPSTREAM_TIMEOUT` | Timeout del proveedor. |
| `UPSTREAM_UNAVAILABLE` | Transporte o status externo no admitido, incluidos 401/403/429/5xx. |
| `INVALID_UPSTREAM_RESPONSE` | JSON o esquema externo inválido. |
| `INTERNAL_ERROR` | Fallo inesperado o salida inválida del servidor. |

La frontera del método público `call_tool` cubre también errores anteriores al cuerpo de una tool. No serializa causas, URLs ni valores rechazados y no intercepta cancelaciones. Las solicitudes de protocolo malformadas siguen bajo responsabilidad del SDK.

## Verification

```powershell
uv run --locked --extra dev pytest -q -m "not integration"
uv run --locked scripts/export_contract.py --check
uvx ruff==0.17.4 check .
```

El exportador consulta metadatos, sin arrancar lifespan. `--check` no escribe; `--write` actualiza el snapshot después de revisar un cambio.

Transporte TCP real con puertos efímeros y fakes de negocio:

```powershell
uv run --locked --extra dev pytest -q -m integration
```

Sonda con los mocks HTTP activos:

```powershell
uv run --locked scripts/probe_mcp_tools.py
```

La sonda usa MCP en memoria y proveedores por HTTP; espera nueve checks y salida 0. El wrapper de transición `uv run --locked scripts/run_mocks.py` ejecuta los mocks desde su propio proyecto.

Ver [evidencia de validación](../docs/VALIDACION_ADOPCION_MCP.md): 154 tests aprobados con bucle temporal sin sockets; la integración TCP y la sonda HTTP permanecen pendientes por restricciones del entorno.
