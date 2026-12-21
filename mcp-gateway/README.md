# MCP Gateway

El Gateway simula API Management en `http://127.0.0.1:8100/tools`. El Host envía las peticiones MCP y el Gateway las dirige únicamente a `http://127.0.0.1:8200/mcp`. CAS y OPA se ejecutan en el simulador del puerto 8300.

## Publicar y autorizar una herramienta local

El contrato procede de `tools/list` del servidor. Tras registrar una herramienta, añade su nombre en dos archivos independientes. Por ejemplo, para una herramienta `add` que requiere el permiso `math:add`:

```yaml
# Gateway: config/publication.yaml
tools:
  add: {published: true}
```

```yaml
# OPA simulado: ../mocks/opa/access.yaml
tools:
  add: {scope: 'math:add', roles: [customer_claims], applications: [host], environments: [local, test]}
```

Usa `GATEWAY_SECURITY__PUBLICATION_FILE` y `OPA_POLICY_FILE` en cada proceso para probar otros archivos. El Gateway y OPA releen sus YAML al listar e invocar. Una publicación ausente o distinta de `true`, o la falta de una autorización expresa, impiden ambas operaciones. Las anotaciones MCP no conceden permisos. La configuración de la demo conserva validaciones adicionales de argumentos y consentimiento; una herramienta de cálculo no las necesita.

Con las dependencias de desarrollo de `mcp-server`, ejecuta `python -m pytest tests/architecture` desde la raíz. El cálculo solo se instala en la copia aislada del servidor que crea la prueba.

## Comprobar los catálogos de la demo

Con el entorno de `mcp-server`, ejecuta desde la raíz `python -m pytest -q -c mcp-server/pyproject.toml tests/fraud/test_customer_catalog.py`. A descubre cinco operaciones y B cuatro. La [prueba de publicación y autorización](../contracts/fraud/README.md#catálogo-de-clientes) comprueba que las llamadas denegadas no lleguen al Server.

## Regresión aislada del asesor

Desde la raíz del repositorio en PowerShell, con los cuatro entornos de Python 3.13 [preparados](../docs/fraud/README.md), ejecuta la prueba local.

```powershell
.\mcp-host\.venv\Scripts\python.exe mcp-gateway\tests\integration\verify_stack.py --bench --opa-outage
```

En la regresión del asesor, un cliente FastMCP de prueba representa al Host. El script inicia tres procesos en puertos libres de Windows con credenciales temporales. Usa la [extensión exclusiva de pruebas](../tests/advisor/README.md), no el catálogo de la demo. Comprueba que dos confirmaciones simultáneas y un reintento dejan un solo abono de S/ 899.00 y la constancia `EXT-0001`. Al terminar cierra los procesos y elimina las credenciales.

- `--bench` mide 30 muestras después de cinco llamadas de calentamiento. Comprueba los límites p95 de 100 ms para el banco, 150 ms para detectar duplicados en 100 movimientos y 120 ms adicionales para listar herramientas a través del Gateway.
- `--opa-outage` repite el arranque con OPA inaccesible. Comprueba que el Gateway responde 503 mientras CAS, el Server y el banco siguen disponibles.

## Ejecutar las pruebas aisladas

Desde esta carpeta, con Python 3.13, uv y la [caché preparada](../docs/fraud/README.md), ejecuta lo siguiente en PowerShell.

```powershell
uv sync --offline --locked
uv run --offline --frozen python -m pytest -q
```

Las pruebas usan claves efímeras, datos ficticios y servicios HTTP en memoria. No requieren procesos auxiliares.

## Iniciar el Gateway local

Configura estas variables en el proceso antes de iniciar. Usa un valor aleatorio distinto para cada enlace y comparte cada credencial únicamente con su contraparte.

| Variable | Valor |
| --- | --- |
| `FRAUD_PUBLIC_KEY_FILE` | Ruta a la clave pública RSA de CAS en formato PEM |
| `FRAUD_HOST_GATEWAY_TOKEN` | Credencial del Host ante el Gateway |
| `FRAUD_GATEWAY_MOCKS_TOKEN` | Credencial del Gateway ante CAS y OPA |
| `FRAUD_GATEWAY_SERVER_TOKEN` | Credencial del Gateway ante el Server |
| `FRAUD_MCP_AUDIENCE` | Audiencia común de CAS, Gateway y Server. El valor predeterminado es `http://127.0.0.1:8100/tools` |

```powershell
$env:APP_PROFILE = 'local'
$env:PYTHONPATH = 'src'
uv run --offline --frozen python -m mcp_gateway.main
```

`load_settings()` lee los YAML y aplica las variables con prefijo `GATEWAY_`. Para usar puertos de prueba, ajusta `GATEWAY_HTTP__PORT`, `GATEWAY_PROXY__SERVER_URL`, `GATEWAY_SECURITY__CAS_URL` y `GATEWAY_SECURITY__OPA_URL`. Mantén los destinos en loopback. Actualiza también la audiencia si cambia la dirección pública. El perfil `prod` exige HTTPS y una lista JSON en `GATEWAY_SECURITY__ALLOWED_HOSTS`. Esta implementación solo cubre `local` y `test`.

## Usar Streamable HTTP

Envía `Authorization: Bearer <JWT>`, `X-Service-Authorization` y `X-Attention-Id` en cada solicitud. Si envías `Origin`, usa el origen local del Host, `http://127.0.0.1:8000`. El Gateway acepta un mensaje JSON-RPC por POST y limita el cuerpo a 262144 bytes por defecto.

Inicializa el cliente en `/tools` y conserva `Mcp-Session-Id` y la versión negociada. El Gateway vincula cada sesión en memoria con el cliente autenticado, la sesión CAS y la atención. Usa un solo proceso. Al reiniciarlo, vuelve a inicializar el cliente.

El Server debe responder en JSON a `initialize` y `tools/list`. Cada página conserva el cursor, los esquemas y las anotaciones visibles. El Gateway comprueba los permisos de cada herramienta con OPA y vuelve a autorizar cada `tools/call`. La caída de CAS u OPA produce HTTP 503. Se admiten `ping`, las notificaciones de inicialización y cancelación, GET para eventos y DELETE para cerrar la sesión.

Usa `X-Consent-Ref` solo en la llamada a `create_claim`. Consulta el [contrato de fraude](../contracts/fraud/README.md) para los permisos y errores.
