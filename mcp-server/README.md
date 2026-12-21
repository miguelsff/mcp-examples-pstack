# MCP Server de fraude

Para la [demo sin conexión](../README.md#ejecutar-la-demo-sin-conexión), prepara los cuatro entornos y ejecuta `bash demo.sh` en Git Bash desde la raíz. El lanzador inicia el Server y los demás procesos. Para otro dominio, sigue la [guía de adaptación y prueba del paquete aislado](../docs/Adaptar-servidor.md).

Por defecto el Server expone Streamable HTTP en `http://127.0.0.1:8200/mcp`. En la demo el cliente A puede registrar reclamos y el cliente B solo puede consultar.

## Ejecutar pruebas locales

Desde `mcp-server`, con Python 3.13 y la caché indicada en la [preparación de entornos](../README.md#1-prepara-los-cuatro-entornos-una-vez), ejecuta lo siguiente en PowerShell.

```powershell
uv sync --offline --locked
uv run --offline --frozen python -m pytest -q
```

Las pruebas generan claves temporales y sustituyen las dependencias HTTP con `httpx.MockTransport`. Comparan las entradas, salidas y anotaciones publicadas por FastMCP con los [contratos](../contracts/fraud/README.md). No requieren servicios activos.

## Instalar solo el Server

Desde la raíz del repositorio, en Windows con Python 3.13 y uv 0.11.29, selecciona una instalación completa de Python. Así evitas que uv elija un intérprete integrado en otra aplicación. Prepara la caché antes de desconectarte:

```powershell
$env:UV_PYTHON = py -3.13 -c "import sys; print(sys.executable)"
uv sync --locked --project mcp-server
```

Para repetir la [prueba del paquete](../tests/fraud/test_server_package.py) desde PowerShell o Bash:

```sh
uv run --offline --no-sync --project mcp-server python -m pytest -q -c mcp-server/pyproject.toml tests/fraud/test_server_package.py
```

Las pruebas construyen una wheel e instalan sus dependencias en un entorno vacío. En `prod` comprueban el arranque y el HTTP 401 ante una petición sin credenciales. El recorrido autenticado usa `local`. El cliente de prueba, el Gateway y los simuladores corren aparte con claves temporales y puertos locales. El proceso instalado no recibe `PYTHONPATH` ni credenciales de nube. Por el Gateway, `get_transactions` devuelve dos movimientos y `summarize_case` consulta Foundry simulado por HTTP. La prueba cambia los productos autorizados en el simulador y reinicia solo el Server en otro directorio vacío. Una nueva conexión MCP con la misma identidad devuelve los cuatro movimientos de la nueva asignación.

### Preparar la entrega manual en PowerShell

Desde la raíz, genera el paquete y exporta las versiones de ejecución. Los dos YAML son ejemplos de configuración del ambiente, no forman parte de la wheel.

```powershell
$destino = Join-Path $env:TEMP ("mcp-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path "$destino/settings" -Force
uv build --offline --wheel mcp-server --out-dir $destino
uv export --offline --locked --project mcp-server --no-dev --no-emit-project --output-file "$destino/runtime.txt" --quiet
Copy-Item mcp-server/config/application.yaml,mcp-server/config/application-local.yaml "$destino/settings"
```

Para instalar, basta con la wheel, `runtime.txt` y los YAML. En una máquina sin la caché preparada, instala con acceso al índice de paquetes, sin `--offline`. Ya no necesitas el repositorio.

```powershell
Set-Location $destino
$env:UV_PYTHON = py -3.13 -c "import sys; print(sys.executable)"
uv venv --offline .venv
$python = ".venv/Scripts/python.exe"
uv pip sync --offline --python $python runtime.txt
uv pip install --offline --python $python (Get-Item *.whl).FullName
uv pip check --offline --python $python
```

Para probar la instalación en local, configura CAS y las API en `settings/application-local.yaml` y prepara las [credenciales de prueba](#probar-el-server-por-separado) en el entorno del proceso. Usa una ruta absoluta para la clave pública. Los servicios de la demo permanecen en loopback. Solo el modelo del resumen puede usar un destino externo autorizado.

```powershell
$env:SERVER_CONFIG_DIR = (Resolve-Path settings).Path
$env:APP_PROFILE = "local"
& $python -I -m mcp_server.server
```

Conecta el cliente al Gateway configurado para este Server. Esta prueba acredita instalación y consulta locales, no disponibilidad de un proveedor real ni despliegue corporativo.

## Arrancar el Server desplegado

Instala la wheel y sus dependencias. Suministra `application.yaml` y `application-prod.yaml` en un directorio de configuración del ambiente. El servicio inicia directamente el módulo `mcp_server.server`. El [ADR 0001](../docs/adr/0001-desplegar-solo-el-mcp-server.md) limita `demo.sh`, el Host local, los simuladores y sus claves de prueba al entorno local.

Completa el YAML de producción con `http.host`, el CAS y los destinos HTTPS autorizados en `security.allowed_hosts`. Configura las API y el modelo que requieran las herramientas activas. Por ejemplo, el catálogo de fraude necesita las URL de banco y pagos, y `summarize_case` usa el recurso y el despliegue de Foundry elegidos en `llm.foundry`. El puerto y la ruta HTTP pueden conservar sus valores de `application.yaml` o definirse para el ambiente.

El entorno de despliegue suministra la identidad del Server por separado.

| Variable | Valor suministrado por el entorno |
| --- | --- |
| `FRAUD_PUBLIC_KEY_FILE` | Ruta absoluta de la clave pública del CAS del ambiente |
| `FRAUD_GATEWAY_SERVER_TOKEN` | Credencial que identifica al Gateway ante el Server |
| `FRAUD_SERVER_MOCKS_TOKEN` | Credencial que identifica al Server ante el CAS. El nombre se conserva en este ejemplo |
| `FRAUD_MCP_AUDIENCE` | Audiencia esperada de los tokens del Gateway del ambiente |
| `SERVER_FOUNDRY_ACCESS_TOKEN` | Token de Microsoft Entra cuando el catálogo activo usa Foundry |

Una vez provistos esos valores, selecciona el perfil y el directorio que contiene los YAML. Este ejemplo usa la instalación en Windows.

```powershell
$env:APP_PROFILE = "prod"
$env:SERVER_CONFIG_DIR = (Resolve-Path settings).Path
./.venv/Scripts/python.exe -I -m mcp_server.server
```

La [prueba del paquete instalado](../tests/fraud/test_server_package.py) arranca el perfil `prod` en un directorio fuera del repositorio. Usa destinos y credenciales de prueba para comprobar la configuración de inicio y el rechazo de solicitudes sin credenciales. La conectividad y autorización con servicios corporativos se verifican en ese ambiente.

## Probar el servidor sin la demo

Antes de sustituir fraude, ejecuta desde la raíz `./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/architecture`. En la copia ya adaptada, sigue las [pruebas del paquete](../docs/Adaptar-servidor.md#5-instalar-y-probar-tu-copia) y los [controles comunes](../docs/Adaptar-servidor.md#6-repetir-la-suite-común).

El ensayo con un catálogo de cálculo copia el servidor a un directorio temporal. Excluye las herramientas, los clientes, los modelos de datos y los archivos de configuración de la demo. Sustituye [el registro](src/mcp_server/registry.py) por [un registro de prueba](../tests/architecture/registry.py). Arranca FastMCP en un puerto local. El cliente usa Streamable HTTP y credenciales temporales.

Las [pruebas de sesión](../tests/architecture/test_sessions.py) usan el CAS simulado por HTTP en modo `security_only` y el cliente compartido de autorización del Host (`mcp-host/src/mcp_host/shared`). No cargan el banco ni el procesador de pagos. Las pruebas de catálogo usan una respuesta controlada de introspección.

Las [pruebas directas](../tests/architecture/test_catalog.py) incluyen la suma pura y seis comprobaciones por catálogo. Un catálogo registra la suma y el otro la multiplicación, con campos y anotaciones distintos. Las [pruebas a través del Gateway](../tests/architecture/test_gateway.py) comprueban además la publicación, el filtrado por OPA y la revocación de permisos durante la sesión. El [ensayo de adaptación](../tests/architecture/test_adaptation.py) instala cada catálogo en una wheel desechable. La wheel de entrega excluye ambos cálculos.

Para probar otra operación con campos obligatorios y sin entradas extra, declara su contrato en [operations.py](../tests/architecture/operations.py) e inclúyela en el registro de prueba. En [conftest.py](../tests/architecture/conftest.py), añade un caso independiente con los tipos de entrada y salida, las anotaciones, los permisos, los argumentos y el resultado esperado. Indica también una operación no registrada y argumentos válidos para invocarla.

Habilita la operación en [publication.yaml](../tests/architecture/publication.yaml) y autorízala en [access.yaml](../tests/architecture/access.yaml). Las pruebas usan copias temporales de ambos archivos y no cambian los permisos de la demo.

## Cambiar las herramientas activas

El [registro](src/mcp_server/registry.py) enumera las herramientas en `TOOLS`. Cada `tool.py` declara sus recursos en `requires`:

- `bank` y `payment` usan la URL del cliente correspondiente y el tiempo de espera de `clients.timeout_seconds` por defecto.
- `window` usa `fraud.duplicate_window_seconds`.
- `llm` prepara el proveedor del resumen con su `prompt.md`.

El Server siempre comprueba las credenciales y la configuración de transporte y seguridad.

Para probar el Server sin modelo, elimina la importación de `summarize_case` y su línea en `TOOLS`. Puedes retirar `features/summarize_case/`, `shared/llm/` y la sección `llm` de los dos YAML efectivos del Server. Reinícialo: el cliente A descubre cuatro operaciones y puede consultar movimientos. El Host conserva su propio modelo. Para volver a las cinco, restaura esos archivos y el registro antes de reiniciar.

Si falta un requisito, no se publica ninguna herramienta. Por ejemplo, `summarize_case: llm.provider: Field required` indica qué clave restaurar. En cambio, si el proveedor deja de responder una vez iniciado el Server, la llamada falla con `upstream_unavailable` sin sustituir el resumen. Las [pruebas de arranque](../tests/fraud/test_startup.py) reproducen ambos casos con copias temporales.

## Probar el Server por separado

Para el arranque independiente con el catálogo de fraude, inicia los [simuladores](../mocks/README.md#probar-el-simulador-por-separado) y configura estas variables en el proceso del Server. Mantén las credenciales fuera del repositorio.

| Variable | Valor |
| --- | --- |
| `FRAUD_PUBLIC_KEY_FILE` | Ruta de la clave pública RSA de CAS en formato PEM |
| `FRAUD_GATEWAY_SERVER_TOKEN` | Credencial aleatoria compartida con el Gateway |
| `FRAUD_SERVER_MOCKS_TOKEN` | Credencial aleatoria distinta, compartida con los simuladores |
| `FRAUD_MCP_AUDIENCE` | Audiencia MCP opcional, por defecto `http://127.0.0.1:8100/tools` |

Para probar el código fuente desde `mcp-server/`, ejecuta en PowerShell lo siguiente.

```powershell
$env:PYTHONPATH = "src"
$env:APP_PROFILE = "local"
uv run --offline --frozen python -m mcp_server.server
```

Con el Gateway activo, conecta el cliente a su dirección predeterminada `http://127.0.0.1:8100/tools`. El Server exige la credencial del Gateway, el JWT canjeado del cliente y la atención asignada en cada solicitud. La sesión MCP queda vinculada al cliente, la sesión de CAS y la atención. El canje en CAS entrega un token distinto para cada API y permiso.

El [application-local.yaml del Server](config/application-local.yaml) elige el proveedor de `summarize_case` mediante `llm.provider`. El valor inicial es `mock` y `llm.mock_url` apunta al [simulador compartido](../mocks/README.md) (`http://127.0.0.1:8300/foundry`). También puedes elegir `ollama`, `foundry` u `openai` en `local`. En `test` solo se admite `mock`.

Consulta [cómo cambiar solo el destino del resumen por YAML](../docs/fraud/Foundry.md) para probar la misma instalación con Chat Completions en loopback o preparar el acceso externo autorizado.

El Server valida los cargos con el banco y contrasta la referencia, si existe, con el procesador. El modelo elige entre redacciones compatibles con esa evidencia. El Server completa el importe después de validar la selección. Si el modelo altera los hechos, falla o supera `llm.timeout_seconds`, la herramienta responde con `isError: true` sin texto de sustitución ni reintentos.

## Efectos de las herramientas

- `get_transactions`, `detect_duplicates`, `verify_payment` y `summarize_case` consultan o analizan datos. La ventana de detección incluye los 60 segundos.
- `verify_payment` comprueba la titularidad de ambos cargos. Si el procesador indica que falta evidencia, devuelve `inconclusive`. Si no responde o su respuesta es inválida, devuelve `isError: true` sin reintentar. Para cambiar el límite de `clients.timeout_seconds` solo en pagos, configura `clients.payment_timeout_seconds` en el YAML. En un arranque directo también puedes usar `SERVER_CLIENTS__PAYMENT_TIMEOUT_SECONDS`.
- `create_claim` exige la referencia privada de consentimiento para el par de movimientos. El mismo cliente y par conservan el identificador aunque se invierta el orden. No se registra una devolución.

El [registro](src/mcp_server/registry.py) solo contiene estas cinco operaciones. Declara en cada `tool.py` un título, descripción, permiso, esquemas, controles y una `Classification` interna. Las cinco herramientas tratan movimientos o solicitudes. La demo utiliza sensibilidad restringida (`restricted`), como recoge el [ADR 0010](../docs/adr/0010-declarar-metadatos-en-python.md). Antes de aplicar estos controles en otro entorno, valida la clasificación con Arquitectura y Seguridad. El adaptador publica únicamente los campos del [contrato MCP](../contracts/fraud/tools.v1.json), sin conceder permisos a partir de anotaciones. Para comprobar las dos sesiones y suspender la escritura, consulta el [procedimiento de prueba](../contracts/fraud/README.md#catálogo-de-clientes).
