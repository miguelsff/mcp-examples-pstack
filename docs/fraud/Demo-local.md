# Probar la demo sin conexión

En Windows, abre Git Bash o Windows PowerShell en la raíz del repositorio. La demo usa Python 3.13 y cuatro entornos separados. No necesita Docker, un modelo descargado, credenciales de nube ni MCP Inspector.

Para iniciar y detener solo el MCP Server desde tu IDE, [usa el modo de desarrollo](Depurar-servidor.md).

## Preparar una sola vez

Instala [uv](https://docs.astral.sh/uv/) y CPython 3.13 para Windows con el lanzador `py`. La referencia local usa uv 0.11.29 y CPython 3.13.14. Abre una terminal sin otro entorno virtual activo. Selecciona la instalación completa para evitar que uv elija el Python integrado en otra aplicación, como LibreOffice.

**Git Bash**

```bash
export UV_PYTHON="$(py -3.13 -c 'import sys; print(sys.executable)' | tr -d '\r')"
"$UV_PYTHON" --version
```

**PowerShell**

```powershell
$env:UV_PYTHON = py -3.13 -c "import sys; print(sys.executable)"
& $env:UV_PYTHON --version
```

Comprueba que aparece `Python 3.13.x`. Repite la selección si cambias de terminal. No añadas `--python 3.13`: esa opción sustituye la ruta elegida.

**En cualquiera de las dos terminales**, sincroniza los cuatro entornos. Esta fase puede descargar paquetes. Si la caché ya está completa, añade `--offline` a cada línea.

```text
uv sync --locked --project mocks
uv sync --locked --project mcp-server
uv sync --locked --project mcp-gateway
uv sync --locked --project mcp-host
```

Cada comando debe terminar sin errores y dejar `.venv/Scripts/python.exe` en su proyecto. Si falta un paquete, completa la caché antes de desconectarte. No cambies los archivos `uv.lock`.

## Arrancar y probar las dos sesiones

Desconecta internet. En **Git Bash** y en **PowerShell** se usa la misma entrada:

```text
./mcp-server/.venv/Scripts/python.exe -m dev demo
```

1. Espera a que aparezca **Demo lista**. Abre la dirección de **Chat** (por defecto, [http://127.0.0.1:8000/](http://127.0.0.1:8000/)). Usa exactamente ese origen.
2. Abre en un editor local el archivo temporal indicado en **Cuentas**. Contiene las contraseñas ficticias de este arranque. No compartas el archivo ni copies sus valores en comandos, registros o capturas.
3. Ingresa como `cliente-a`. Pulsa **Me cobraron dos veces**. Comprueba que puedes editar el borrador y que **Trazabilidad** sigue sin peticiones. Deja la frase original y pulsa **Enviar**. Comprueba el resumen y pulsa **Registrar reclamo**. El primer registro muestra `REC-0001` y queda en revisión. No implica un abono.
4. Pulsa **Salir** e ingresa como `cliente-b`. Elige «Tengo un cobro duplicado» y responde «S/ 35». El resumen indica que son compras distintas. No se ofrece el registro.
5. En la terminal pulsa **Intro** o **Ctrl+C**. El lanzador detiene sus cuatro procesos y elimina el directorio temporal. Al iniciar de nuevo se generan otras contraseñas y el banco simulado vuelve a su estado inicial. Repite los pasos en la otra terminal.

Con la configuración local inicial, el Host habla con el Gateway en `8100/tools` y el Gateway con el Server en `8200/mcp`. CAS, OPA, banco, pagos y [Foundry simulado](Foundry.md) comparten el puerto 8300. Todos usan `127.0.0.1`. Si un puerto ya está en uso, no cierres procesos ajenos: añade `--dynamic-ports` al comando y usa las direcciones que anuncie.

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

Con los cuatro entornos preparados:

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/integration/test_demo.py
```

La prueba usa la API HTTP del chat con sesiones independientes. Comprueba el registro, el resumen y el cierre. Verifica que otro proceso siga activo y que la demo arranque de nuevo.

La prueba limita las conexiones y la resolución de nombres de Python al loopback. Contrasta los destinos TCP de las solicitudes con los servicios anunciados. La instrumentación solo cubre el lanzador y sus procesos hijos. No modifica el cortafuegos del equipo ni simula un navegador.
