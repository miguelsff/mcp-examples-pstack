# mcp-client-example

Cliente MCP tipado sobre `MCPStreamableHTTPTool` de Microsoft Agent Framework. Incluye los paquetes instalables `mcp_client` y `agent_demo`.

## Interface

`build_tools_client(settings=None)` crea un `AgentFrameworkToolsClient`. Usarlo con `async with` abre y cierra una sesión MCP compartida por las llamadas. Sus métodos implementan BankingToolsPort y devuelven AccountDTO, BalanceDTO, CardDTO, MovementDTO o strings según cada tool.

| Componente | Responsabilidad |
| --- | --- |
| `domain/` | Puerto, DTOs y errores propios. |
| `application/banking.py` | Consultas de cuentas/tarjetas, cuota y resumen. |
| `infrastructure/mcp/agent_tools_client.py` | Transporte y validación de envelopes/resultados. |
| `bootstrap.py` | Composición del cliente concreto. |
| `agent_demo/main.py` | Secuencia fija de consola. No es un chat conversacional. |

## Instalación y ejecución

Desde este directorio:

```powershell
uv sync --locked --extra dev
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

| Variable | Default |
| --- | --- |
| `MCP_SERVER_URL` | `http://127.0.0.1:8000/mcp` |
| `MCP_SERVER_NAME` | `mcp-server-example` |
| `MCP_DEMO_CUSTOMER_ID` | `CUST-0001` |

Se carga el `.env` del directorio actual; las variables del proceso tienen prioridad. La URL debe ser HTTP/HTTPS sin credenciales incrustadas ni fragmento.

Con [mocks](../mocks/README.md) y [servidor](../mcp-server-example/README.md) activos en otras terminales:

```powershell
uv run --locked scripts/run_demo.py
```

Con los datos incluidos se esperan siete tools, dos cuentas y dos tarjetas de CUST-0001, saldo principal de 6433.70 PEN, cuota 94.56 y un resumen que empieza con `Resumen generado localmente (mock-foundry)`. La salida esperada es 0.

## Invariants

El cliente conserva sus DTOs y no importa código del servidor ni mocks de desarrollo. Los datos se validan antes de entregarlos a los casos de uso; no se convierten resultados nulos o numéricos en strings aparentando éxito.

| Error | Significado |
| --- | --- |
| `ToolCallError` | La tool rechazó la operación. |
| `ToolContractError` | Respuesta vacía, JSON inválido o forma/tipos incompatibles. |
| `ToolTransportError` | Fallo de conexión o de la llamada MCP. |

Los dos últimos heredan de ToolCallError. Los mensajes públicos no incluyen el detalle original del transporte.

## Side Effects

Envía llamadas al servidor MCP. El caso de uso de cuentas consulta saldo y movimientos concurrentemente en la misma sesión. El resumen depende del LLM detrás del servidor; este cliente no construye un modelo. La demo imprime datos sintéticos en la consola.

## Verification

Desde este directorio:

```powershell
uv run --locked --extra dev pytest -q -m "not integration"
uvx ruff==0.17.4 check .
```

Las pruebas de negocio usan un fake del puerto. Las del adaptador usan un servidor MCP fake propio en memoria o respuestas controladas; no dependen de mocks compartidos.

Para iniciar los servicios reales automáticamente y ejecutar la demo, instalar antes los otros dos proyectos y ejecutar:

```powershell
uv run --locked --extra dev pytest -q -m integration
```

El test utiliza puertos efímeros, procesos separados, espera acotada y limpieza en finally. Ver [evidencia](../docs/VALIDACION_ADOPCION_MCP.md): 32 tests aprobados con un bucle temporal sin sockets; la integración TCP real sigue pendiente en este entorno.
