# Simular el reclamo por cargo duplicado

Desde la raíz, [ejecuta la demo](../README.md#ejecutar-la-demo-sin-conexión) con `bash demo.sh`. Un solo proceso en `127.0.0.1:8300` atiende las [rutas del contrato](../contracts/fraud/README.md) de CAS, OPA, banco, pagos y Foundry simulado. Al reiniciarlo se borran las sesiones y los reclamos.

Los modos demo y `dev` ya entregan las [dos contraseñas ficticias](../docs/fraud/Demo-local.md#cuentas-de-demo), el PEM de prueba y una credencial distinta por cada servicio que habla con `mocks`.

## Probar el simulador por separado

Solo para un arranque independiente desde `mocks/`, configura estas variables. Usa datos ficticios y guarda los secretos fuera del repositorio.

| Variable | Valor |
| --- | --- |
| `FRAUD_PRIVATE_KEY_FILE` | Ruta del archivo PEM de la clave privada RSA de prueba sin cifrar, de al menos 2048 bits. El Gateway y el Server usan solo su clave pública. |
| `FRAUD_CUSTOMER_A_PASSWORD`, `FRAUD_CUSTOMER_B_PASSWORD` | Contraseñas distintas de `cliente-a` (rol `customer_claims`) y `cliente-b` (rol `customer_read`). |
| `FRAUD_HOST_MOCKS_TOKEN`, `FRAUD_GATEWAY_MOCKS_TOKEN`, `FRAUD_SERVER_MOCKS_TOKEN` | Una credencial distinta por servicio. Provee valores aleatorios al iniciar `mocks` por separado. Cada cliente envía la suya en `X-Service-Authorization`. |
| `APP_PROFILE` | Opcional. Admite `local` y `test`. |
| `FRAUD_MOCKS_PORT` | Opcional. Por defecto, `8300` en `127.0.0.1`. El puerto determina el emisor de CAS y las audiencias de las API. |
| `FRAUD_MCP_AUDIENCE` | Opcional. Por defecto, `http://127.0.0.1:8100/tools`. |

Con la caché de uv preparada y Python 3.13, ejecuta estos comandos en PowerShell.

```powershell
uv sync --offline --locked
uv run --offline --frozen python main.py
```

## Sesiones y reclamos

El Host inicia sesión en `POST /cas/login` y canjea el JWT del canal (`/channel`) en `POST /cas/exchange/mcp`, sin enviar identidad, audiencia ni permisos. En cada salto, CAS comprueba el servicio y el JWT. La sesión y el JWT para MCP duran hasta 15 minutos; el consentimiento para el par hasta 2 minutos y el canje a una API de negocio hasta 30 segundos, sin prolongar la sesión. Al cerrar sesión se revocan las credenciales.

El banco registra un reclamo por cliente y par confirmado.

## Pruebas

Desde `mocks/`, ejecuta la suite sin iniciar servidores externos. Las pruebas preparan sus propias credenciales temporales y verifican los tres veredictos con los datos de ambos clientes.

```powershell
uv run --offline --frozen python -m pytest tests -q
```

## Escenarios de Foundry para el chat

El mismo proceso de `main.py` ofrece `GET /foundry/scenarios` en el puerto de los simuladores (8300 por defecto). El Host configura la URL base en `llm.mock_url`, por ejemplo `http://127.0.0.1:8300/foundry`. No se necesita otro proceso ni una clave de nube.

El MCP Server usa esa misma base para `POST /foundry/summary`. Envía `prompt` y `choices` (dos redacciones sin datos del cliente). El simulador responde con la primera opción en `summary`. No recibe credenciales, identificadores de cargos ni importes.

El simulador lee [scenarios.yaml](scenarios.yaml) al arrancar. Para cambiar las frases de la demo, edita ese archivo y reinicia la demo. En una prueba independiente puedes indicar otro archivo con `FRAUD_SCENARIOS_FILE` en el proceso del simulador. Usa solo frases y datos ficticios públicos: este endpoint local no requiere credenciales. Cada escenario tiene un `name` único, una lista de frases `messages` sin repetir y pasos `tools` con nombre y argumentos opcionales. Las frases respetan el límite del formulario (500 unidades UTF-16). No admite condicionales ni bucles.

La referencia `${get_transactions.transactions}` ocupa todo el valor del argumento. No se puede interpolar en un texto, una clave, una lista u otro objeto. El Host toma el campo del resultado de esa lectura en la ejecución actual y conserva su tipo, incluida la lista vacía. Los resultados no se vuelven a interpretar como expresiones. Cada herramienta aparece como máximo una vez en la secuencia. Una referencia ausente o incompatible detiene el recorrido antes de la siguiente llamada. Consulta las [reglas de lectura del Host](../mcp-host/README.md#personalizar-los-ejemplos).
