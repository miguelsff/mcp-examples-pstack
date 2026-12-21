# MCP Server de fraude

El Server expone Streamable HTTP en `http://127.0.0.1:8200/mcp`. En la demo el cliente A puede registrar reclamos y el cliente B solo puede consultar. La autorización de extornos se conserva únicamente en las pruebas de regresión del asesor.

## Ejecutar pruebas locales

Desde `mcp-server`, con Python 3.13 y la caché indicada en la [guía local](../docs/fraud/README.md), ejecuta lo siguiente en PowerShell.

```powershell
uv sync --offline --locked
uv run --offline --frozen python -m pytest -q
```

Las pruebas generan claves temporales y sustituyen las dependencias HTTP con `httpx.MockTransport`. Comparan las entradas, salidas y anotaciones publicadas por FastMCP con los [contratos](../contracts/fraud/README.md). No requieren servicios activos.

### Probar el servidor sin la demo

Desde la raíz del repositorio, con el entorno Python del servidor activo, ejecuta `python -m pytest tests/architecture -q`.

La suite copia el servidor a un directorio temporal. Excluye las herramientas, los clientes, los modelos de datos y los archivos de configuración de la demo. Sustituye [el registro](src/mcp_server/registry.py) por [un registro de prueba](../tests/architecture/registry.py) y arranca FastMCP en un puerto local. El cliente usa Streamable HTTP y credenciales temporales. Las [pruebas de sesión](../tests/architecture/test_sessions.py) usan el CAS simulado por HTTP en modo `security_only` y el cliente compartido de autorización del Host (`mcp-host/src/mcp_host/shared`), sin cargar el banco, pagos ni mensajería. Las restantes usan una respuesta controlada de introspección.

Las [pruebas directas](../tests/architecture/test_catalog.py) incluyen la suma pura y seis comprobaciones por catálogo. Un catálogo registra la suma y el otro la multiplicación, con campos y anotaciones distintos. Las [pruebas a través del Gateway](../tests/architecture/test_gateway.py) comprueban además la publicación, el filtrado por OPA y la revocación de permisos durante la sesión. Los cálculos quedan fuera del paquete del servidor.

Para probar otra operación con campos obligatorios y sin entradas extra, declara su contrato en [operations.py](../tests/architecture/operations.py) e inclúyela en el registro de prueba. En [conftest.py](../tests/architecture/conftest.py), añade un caso independiente con los tipos de entrada y salida, las anotaciones, los permisos, los argumentos y el resultado esperado. Indica también una operación no registrada y argumentos válidos para invocarla.

Habilita la operación en [publication.yaml](../tests/architecture/publication.yaml) y autorízala en [access.yaml](../tests/architecture/access.yaml). Las pruebas usan copias temporales de ambos archivos y no cambian los permisos de la demo.

## Iniciar el servidor

Arranca primero los simuladores del puerto 8300. Configura estas variables en el proceso del Server. Mantén las credenciales fuera del repositorio.

| Variable | Valor |
| --- | --- |
| `FRAUD_PUBLIC_KEY_FILE` | Ruta de la clave pública RSA de CAS en formato PEM |
| `FRAUD_GATEWAY_SERVER_TOKEN` | Credencial aleatoria compartida con el Gateway |
| `FRAUD_SERVER_MOCKS_TOKEN` | Credencial aleatoria distinta, compartida con los simuladores |
| `FRAUD_MCP_AUDIENCE` | Audiencia MCP opcional, por defecto `http://127.0.0.1:8100/tools` |

```powershell
$env:PYTHONPATH = "src"
$env:APP_PROFILE = "local"
$env:SERVER_LLM__PROVIDER = "mock"
uv run --offline --frozen python -m mcp_server.server
```

Conecta el cliente al Gateway en `http://127.0.0.1:8100/tools`. El Server exige la credencial del Gateway, el JWT canjeado del cliente y la atención asignada en cada solicitud. La sesión MCP queda vinculada al cliente, la sesión de CAS y la atención. El canje en CAS entrega un token distinto para cada API y permiso.

El perfil `test` usa `mock`. En `local`, quita `SERVER_LLM__PROVIDER` para usar Ollama. El proveedor elige entre redacciones verificadas. Si no responde o altera los hechos, el resumen usa `source=template`. El adaptador de Foundry admite una función externa y queda desconectado en esta demo.

## Efectos de las herramientas

- `get_transactions`, `detect_duplicates`, `verify_payment` y `summarize_case` consultan o analizan datos. La ventana de detección incluye los 60 segundos.
- `verify_payment` comprueba la titularidad de ambos cargos. Si el procesador indica que falta evidencia, devuelve `inconclusive`. Si no responde o su respuesta es inválida, devuelve `isError: true` sin reintentar. Configura `clients.payment_timeout_seconds` o `SERVER_CLIENTS__PAYMENT_TIMEOUT_SECONDS` para usar un límite distinto de `clients.timeout_seconds`.
- `create_claim` exige la referencia privada de consentimiento para el par de movimientos.
- `reverse_transaction` solo recibe `claim_id`. Si se pierde la respuesta o la confirmación ya se usó, consulta la constancia bancaria con permiso de lectura. No reenvía el extorno automáticamente.
- `notify_customer` obtiene del banco el destinatario y la plantilla. Ante un envío incierto, consulta ese intento por su identificador. Si la consulta tampoco lo aclara, devuelve `outcome_unknown` sin reenviar.
