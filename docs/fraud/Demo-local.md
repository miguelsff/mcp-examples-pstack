# Probar la demo sin conexión

[Levanta el entorno desde la raíz](../../README.md#ejecutar-la-demo-sin-conexión). Con el chat abierto, prueba las dos cuentas de esta guía para comparar los permisos, revisar la traza y diagnosticar rechazos. Los datos son ficticios. Registrar un reclamo no devuelve dinero.

`demo.sh` usa el perfil `local`. Para reiniciar solo el Server desde el IDE, usa el [modo de desarrollo](Depurar-servidor.md). Para instalar el paquete fuera de la demo, consulta el [arranque del Server desplegado](../../mcp-server/README.md#arrancar-el-server-desplegado).

## Preparar una sola vez

En Windows, abre una terminal sin otro entorno virtual activo. Las [órdenes de preparación](../../README.md#1-prepara-los-cuatro-entornos-una-vez) seleccionan CPython 3.13 mediante `py` para evitar que uv elija el Python integrado en otra aplicación. La referencia local usa uv 0.11.29 y CPython 3.13.14.

Si prefieres preparar los entornos en PowerShell, sustituye la línea `export UV_PYTHON=…` por estas dos y ejecuta las mismas cuatro órdenes de `uv sync`.

```powershell
$env:UV_PYTHON = py -3.13 -c "import sys; print(sys.executable)"
& $env:UV_PYTHON --version
```

Comprueba que aparece `Python 3.13.x` y que cada proyecto tiene `.venv/Scripts/python.exe`. Si falta un paquete en la caché, completa la instalación con conexión antes de probar la demo sin red. Para iniciar el entorno, vuelve a Git Bash.

### Claves de prueba del CAS

El script reutiliza `cas-private.pem` y `cas-public.pem` de [dev/fixtures](../../dev/fixtures/). Son claves de prueba para el CAS simulado. La clave privada está disponible para quien tenga una copia del repositorio, así que se usa exclusivamente en la demo local.

Si tienes otro par de prueba, puedes indicar sus rutas mediante `FRAUD_PRIVATE_KEY_FILE` y `FRAUD_PUBLIC_KEY_FILE`. Si falta uno de los archivos, la demo identifica la ruta y detiene el arranque.

## Cuentas de demo

Prueba las cuentas en orden. Antes de salir de cada sesión, revisa la última herramienta en **Trazabilidad**.

| Usuario y contraseña | Qué hacer | Qué debes ver |
| --- | --- | --- |
| `cliente-a` · `demo-a` | Pulsa **Me cobraron dos veces**. Revisa el borrador, pulsa **Enviar** y luego **Registrar reclamo**. | Dos cargos de S/ 899 en Electro Perú. El primer reclamo queda en revisión con el código `REC-0001`. La traza termina en `create_claim`. |
| `cliente-b` · `demo-b` | Pulsa **Salir** y entra con la segunda cuenta. Elige **Tengo un cobro duplicado**. Se envía al instante. Responde **S/ 35**. | El resumen indica dos compras distintas. La cuenta es de solo lectura. La traza termina en `summarize_case`. |

Las dos cuentas ficticias se mantienen entre arranques de `bash demo.sh` y `bash demo.sh dev`. Ambos modos usan cinco credenciales de prueba fijas entre procesos. El lanzador entrega cada valor únicamente a los dos procesos de su enlace.

## Puertos y destinos

Abre la dirección exacta de **Chat** que aparece en la terminal. El Host, el Gateway y el Server toman `http.port` de `application.yaml`, con prioridad para `application-local.yaml`. La configuración inicial usa `8000` para el Host, `8100/tools` para el Gateway y `8200/mcp` para el Server. CAS, OPA, banco, pagos y Foundry simulado comparten el puerto `8300`. Todos escuchan en `127.0.0.1` con los valores iniciales. [Foundry simulado](Foundry.md)

Si un puerto está ocupado, el script indica el servicio y el puerto. Si el conflicto es con una instancia anterior de la demo, ciérrala antes de volver a iniciar. Para cambiar de puerto, edita `http.port` en el YAML local del componente. Si cambias el puerto del Gateway, actualiza `mcp.gateway_url` en el Host. Si cambias el del Server, actualiza `proxy.server_url` en el Gateway.

## Seguir una petición y localizar un rechazo

En **Trazabilidad**, elige **Petición del chat** antes de cerrar la sesión. Contrasta el identificador, el componente, la operación, la duración en milisegundos y el resultado.

1. Como A, envía «Me cobraron dos veces». Identifica el listado, la autorización de `get_transactions`, la titularidad y la consulta al banco.
2. En [publication.yaml](../../mcp-gateway/config/publication.yaml), cambia solo `tools.create_claim.published` a `false`. No reinicies el Server. Pulsa **Registrar reclamo** antes de que transcurran 120 segundos desde la propuesta.
3. Espera **Último paso: Host · Catálogo de la sesión · Denegado**. El Host no solicita el registro. Una propuesta vencida no prueba la suspensión. Si vence, restaura `true` y repite con una propuesta nueva.
4. Restaura `true`. Repite el recorrido en una sesión nueva. Confirmar el mismo par conserva el número. **Cancelar** termina sin enviar la escritura.

El rechazo anterior ocurre en el Host. Para comprobar un rechazo en el Gateway, ejecuta [la prueba de trazas](../../tests/fraud/test_tracing.py):

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/fraud/test_tracing.py
```

La prueba permite descubrir la consulta, pero OPA deniega la llamada. La traza termina en el Gateway antes de ejecutar la herramienta. Revisa los pasos, no las credenciales ni los movimientos.

Para comprobar en [Chromium](../../mcp-host/README.md#verificar-el-chat-de-clientes) un rechazo anterior a OPA, ejecuta:

```text
./mcp-host/.venv/Scripts/python.exe mcp-host/tests/ui/verify_ui.py --gateway-limit
```

Esta prueba configura un límite de 400 bytes solo en su Gateway. La consulta de movimientos funciona, pero el Gateway rechaza la petición de detección con HTTP 413. El chat informa de la indisponibilidad y el panel termina en **Gateway · Límite de tamaño de la petición · detect_duplicates · Denegado**. El Server no ejecuta la detección.

## Verificar el recorrido con pytest

Detén la demo y ejecuta desde la raíz la prueba de integración.

```text
./mcp-host/.venv/Scripts/python.exe -m pytest -q -c mcp-host/pyproject.toml tests/integration/test_demo.py
```

La prueba usa la API HTTP del chat con sesiones independientes. Comprueba el registro desde un puerto definido en el YAML local, el resumen y el cierre. Si un proceso ajeno ocupa un puerto que pide el YAML, comprueba que ambos modos avisen y dejen ese proceso intacto. Con una clave ficticia disponible en la terminal, verifica que el YAML predeterminado mantiene el simulador y que ningún proceso recibe la clave. Comprueba también que las dos cuentas puedan iniciar sesión con las mismas contraseñas después de reiniciar la demo.

La prueba limita las conexiones y la resolución de nombres de Python al loopback. Contrasta los destinos TCP de las solicitudes con los servicios anunciados. La instrumentación solo cubre el lanzador y sus procesos hijos. No modifica el cortafuegos del equipo ni simula un navegador.
