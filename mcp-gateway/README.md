# MCP Gateway

El Gateway simula API Management. En la [demo sin conexión](../README.md#ejecutar-la-demo-sin-conexión), `bash demo.sh` lo inicia con los demás componentes. Por defecto recibe las peticiones MCP del Host en `http://127.0.0.1:8100/tools` y las dirige al Server en `http://127.0.0.1:8200/mcp`. CAS y OPA comparten el puerto 8300. Para [cambiar los puertos](../docs/fraud/Demo-local.md#puertos-y-destinos) edita los YAML locales.

## Publicar y autorizar una herramienta local

El contrato procede de `tools/list` del servidor. Tras registrar una herramienta, añade su entrada bajo `tools` en [publication.yaml](config/publication.yaml) y [access.yaml](../mocks/opa/access.yaml). Conserva las demás entradas. Por ejemplo, para una herramienta `add` que requiere el permiso `math:add`:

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

El Gateway y OPA releen sus YAML al listar e invocar. Una publicación ausente o distinta de `true`, o la falta de una autorización expresa, impiden ambas operaciones. Las anotaciones MCP no conceden permisos. La configuración de la demo conserva validaciones adicionales de argumentos y consentimiento para las operaciones que las requieren.

El [ensayo de adaptación](../docs/Adaptar-servidor.md#1-comprobar-el-entorno) instala el cálculo en una copia aislada del Server.

## Comprobar los catálogos de la demo

Con los entornos preparados, ejecuta desde la raíz `./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/fraud/test_customer_catalog.py`. A descubre cinco operaciones y B cuatro. La [prueba de publicación y autorización](../contracts/fraud/README.md#catálogo-de-clientes) comprueba que las llamadas denegadas no lleguen al Server.

## Ejecutar las pruebas aisladas

Desde esta carpeta, con Python 3.13, uv y la [caché preparada](../README.md#1-prepara-los-cuatro-entornos-una-vez), ejecuta lo siguiente en PowerShell.

```powershell
uv sync --offline --locked
uv run --offline --frozen python -m pytest -q
```

Las pruebas usan claves efímeras, datos ficticios y servicios HTTP en memoria. No requieren procesos auxiliares.

## Probar el Gateway por separado

Solo para un arranque independiente desde `mcp-gateway/`, configura estas variables en el proceso. Usa un valor aleatorio distinto para cada enlace y comparte cada credencial únicamente con su contraparte.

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

En pruebas aisladas puedes seleccionar otros archivos con `GATEWAY_SECURITY__PUBLICATION_FILE` en el Gateway y `OPA_POLICY_FILE` en los simuladores. Para puertos de prueba, ajusta `GATEWAY_HTTP__PORT`, `GATEWAY_PROXY__SERVER_URL`, `GATEWAY_SECURITY__CAS_URL` y `GATEWAY_SECURITY__OPA_URL`. Mantén los destinos en loopback y actualiza la audiencia si cambia la dirección pública. El lanzador de la demo filtra estas variables.

## Usar Streamable HTTP

Desde el Host, envía `Authorization: Bearer <JWT>`, `X-Service-Authorization` y `X-Attention-Id` en cada solicitud. El [Inspector](../docs/fraud/Inspector.md) usa su propia sesión sin la cabecera de servicio del Host. Si envías `Origin`, usa el origen local del Host, por defecto `http://127.0.0.1:8000`. El Gateway acepta un mensaje JSON-RPC por POST y limita el cuerpo a 262144 bytes por defecto.

Inicializa el cliente en `/tools` y conserva `Mcp-Session-Id` y la versión negociada. El Gateway vincula cada sesión en memoria con el cliente autenticado, la sesión CAS y la atención. Usa un solo proceso. Al reiniciarlo, vuelve a inicializar el cliente.

El Server debe responder en JSON a `initialize` y `tools/list`. Cada página conserva el cursor, los esquemas y las anotaciones visibles. El Gateway comprueba los permisos de cada herramienta con OPA y vuelve a autorizar cada `tools/call`. La caída de CAS u OPA produce HTTP 503. Se admiten `ping`, las notificaciones de inicialización y cancelación, GET para eventos y DELETE para cerrar la sesión.

Usa `X-Consent-Ref` solo en la llamada a `create_claim`. Consulta el [contrato de fraude](../contracts/fraud/README.md) para los permisos y errores.
