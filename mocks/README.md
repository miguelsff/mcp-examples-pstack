# Simular el reclamo por cargo duplicado

Desde `mocks`, inicia el simulador de fraude por separado. Un solo proceso atiende las [rutas privadas del contrato](../contracts/fraud/README.md) de CAS, OPA, banco, pagos y mensajes. Al reiniciarlo se borran las sesiones, reclamos, abonos y avisos. Los ejemplos de cuentas, tarjetas y Foundry siguen usando `run_mocks.py`.

Configura las variables de entorno antes del arranque. Usa solo datos ficticios y guarda los secretos fuera del repositorio.

| Variable | Valor |
| --- | --- |
| `FRAUD_PRIVATE_KEY_FILE` | Ruta del archivo PEM de la clave privada RSA de prueba sin cifrar, de al menos 2048 bits. El Gateway y el Server usan solo su clave pública. |
| `FRAUD_CUSTOMER_A_PASSWORD`, `FRAUD_CUSTOMER_B_PASSWORD` | Contraseñas distintas de `cliente-a` (rol `customer_claims`) y `cliente-b` (rol `customer_read`). |
| `FRAUD_HOST_MOCKS_TOKEN`, `FRAUD_GATEWAY_MOCKS_TOKEN`, `FRAUD_SERVER_MOCKS_TOKEN` | Una credencial aleatoria distinta por servicio. Cada cliente envía la suya en `X-Service-Authorization`. |
| `APP_PROFILE` | Opcional. Admite `local` y `test`. |
| `FRAUD_MOCKS_PORT` | Opcional. Por defecto, `8300` en `127.0.0.1`. El puerto determina el emisor de CAS y las audiencias de las API. |
| `FRAUD_MCP_AUDIENCE` | Opcional. Por defecto, `http://127.0.0.1:8100/tools`. |

Con la caché de uv preparada y Python 3.13, ejecuta estos comandos en PowerShell.

```powershell
uv sync --offline --locked
uv run --offline --frozen python main.py
```

El Host inicia sesión en `POST /cas/login` y canjea el JWT del canal (`/channel`) en `POST /cas/exchange/mcp`, sin enviar identidad, audiencia ni permisos. En cada salto, CAS comprueba el servicio y el JWT. La sesión y el JWT para MCP duran hasta 15 minutos; el consentimiento para el par hasta 2 minutos y el canje a una API de negocio hasta 30 segundos, sin prolongar la sesión. Al cerrar sesión se revocan las credenciales.

Solo para regresiones de extorno, el perfil `test` admite `FRAUD_ADVISOR_PASSWORD` en ausencia de ambas contraseñas de cliente. La demo no acepta un asesor ni ofrece confirmaciones de extorno.

El banco registra un reclamo por cliente y par. Solo abona el cargo que identifica el procesador. Dos confirmaciones válidas simultáneas reciben la misma constancia. Si se reutiliza una confirmación consumida, el canje de escritura y el POST bancario devuelven 409. Mientras siga vigente, se puede canjear para lectura y recuperar la constancia con `GET /bank/claims/{claim_id}/reversal`. El aviso requiere una solicitud aparte. Para consultar un envío incierto, usa `GET /messages/notifications` con el mismo `claim_id` y `request_id`.

Ejecuta la suite sin iniciar servidores externos. Las pruebas preparan sus propias credenciales temporales y usan una instancia aislada de A02 para los otros dos veredictos.

```powershell
uv run --offline --frozen python -m pytest tests -q
```

## Escenarios de Foundry para el chat

El mismo proceso de `main.py` ofrece `GET /foundry/scenarios` en el puerto de los simuladores (8300 por defecto). El Host configura la URL base en `llm.mock_url`, por ejemplo `http://127.0.0.1:8300/foundry`. No se necesita otro proceso ni una clave de nube. El ejemplo independiente del puerto 8003 no participa en el chat.

El MCP Server usa esa misma base para `POST /foundry/summary`. Envía `prompt` y `choices` (dos redacciones sin datos del cliente). El simulador responde con la primera opción en `summary`. No recibe credenciales, identificadores de cargos ni importes.

El simulador lee [scenarios.yaml](scenarios.yaml) al arrancar. Para usar otro archivo, configura `FRAUD_SCENARIOS_FILE` en su proceso. Usa solo frases y datos ficticios públicos: este endpoint local no requiere credenciales. Cada escenario tiene un `name` único, una lista de frases `messages` sin repetir y pasos `tools` con nombre y argumentos opcionales. Las frases respetan el límite del formulario (500 unidades UTF-16). No admite condicionales ni bucles.

La referencia `${get_transactions.transactions}` ocupa todo el valor del argumento. No se puede interpolar en un texto, una clave, una lista u otro objeto. El Host toma el campo del resultado de esa lectura en la ejecución actual y conserva su tipo, incluida la lista vacía. Los resultados no se vuelven a interpretar como expresiones. Cada herramienta aparece como máximo una vez en la secuencia. Una referencia ausente o incompatible detiene el recorrido antes de la siguiente llamada. Consulta las [reglas de lectura del Host](../mcp-host/README.md#personalizar-los-ejemplos).

## Ejemplos independientes de cuentas, tarjetas y Foundry

Tres APIs sintéticas para desarrollo. Este proyecto tiene su propio `pyproject.toml`, `uv.lock` y entorno; los componentes productivos no lo importan.

### Interface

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

### Instalación y arranque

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

### Invariants

Cuentas, tarjetas y movimientos se leen de `data/` usando rutas relativas al módulo. Los IDs y resultados son sintéticos; no se requiere Azure ni autenticación. No hay escrituras ni estado bancario persistente. Cada request vuelve a leer los archivos de datos.

### Side Effects

Abre tres puertos HTTP locales. No hace llamadas a APIs reales. El mock LLM refleja en su texto la información recibida, por lo que debe usarse con datos sintéticos.

### Verification

La CLI y las funciones de cuentas, tarjetas y Chat Completions se comprobaron directamente. El flujo HTTP completo está definido en `mcp-client-example/tests/integration/test_server_compatibility.py` y requiere instalar este proyecto, servidor y cliente.

Los tests unitarios de esos componentes usan fakes propios y no importan estos módulos. La evidencia y la limitación de TCP del entorno están en [VALIDACION_ADOPCION_MCP.md](../docs/VALIDACION_ADOPCION_MCP.md).
