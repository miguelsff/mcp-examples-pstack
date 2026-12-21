# Depurar el MCP Server sin reiniciar el chat

Prepara [los cuatro entornos Python](Demo-local.md#preparar-una-sola-vez). Abre la raíz del repositorio en el IDE y ejecuta en Git Bash o PowerShell:

```text
./mcp-server/.venv/Scripts/python.exe -m dev dev
```

El primer `dev` identifica el módulo Python y el segundo selecciona el modo de desarrollo. Espera **Entorno listo**. El lanzador controla los simuladores, el Gateway y el Host. **Server** indica la dirección que usará el servidor; todavía no está escuchando. Si un puerto está ocupado, añade `--dynamic-ports` y usa las direcciones anunciadas.

1. Abre **Chat**. Ingresa como `cliente-a` con la contraseña del archivo local de **Cuentas**. Envía «Me cobraron dos veces». El chat indica que el servicio no está disponible. La sesión sigue abierta.
2. Configura la depuración de Python. Usa el intérprete `mcp-server/.venv/Scripts/python.exe`, el directorio de trabajo de la raíz del repositorio, el **módulo** `dev.server` y un único argumento: la ruta completa de **IDE** que imprime el lanzador. Pasa la ruta, no el contenido. El archivo contiene credenciales efímeras del servidor; no lo compartas ni lo guardes en el proyecto. No uses el archivo de Cuentas como argumento.
3. En [server.py](../../mcp-server/src/mcp_server/server.py), coloca un punto de interrupción en la línea que adapta `catalog.tools`, justo después de `build_catalog`. Inicia la depuración y evalúa `[tool.name for tool in catalog.tools]`. Debes ver las cinco herramientas. Continúa la ejecución antes de enviar otra solicitud.
4. En el mismo chat vuelve a escribir la frase. Comprueba en el panel de trazabilidad `Gateway · tools/list` y la ejecución de `get_transactions`. Pulsa **Registrar reclamo**. Anota el número, por ejemplo `REC-0001`. Pulsa **Salir**, vuelve a entrar como A y solicita otra revisión. Deja esta segunda propuesta sin responder.
5. Detén **solo** el servidor desde el IDE. En [registry.py](../../mcp-server/src/mcp_server/registry.py), retira `create_claim` de la lista de herramientas y su importación. Guarda y vuelve a depurar con la misma ruta **IDE**. Verifica en el punto de interrupción las cuatro lecturas y continúa. Sin recargar el chat, intenta aceptar la propuesta anterior: la autorización debe fallar. Vuelve a enviar la frase. Debe aparecer el resumen sin una propuesta de registro.
6. Detén el servidor y restaura los dos elementos que retiraste. Inícialo otra vez y continúa tras comprobar las cinco herramientas. Pulsa **Salir** e ingresa de nuevo como A para empezar otra conversación. Repite el registro del mismo par de cargos. El banco conserva el número.
7. Pulsa **Intro** en la terminal del lanzador. Comprueba que la sesión de depuración y el proceso del servidor siguen activos. Ahora detén el servidor en el IDE. Al cerrar el entorno se borran los archivos temporales; en el próximo arranque usa la nueva ruta **IDE**.

Para contrastar los procesos antes y después de cada reinicio, ejecuta en PowerShell (sustituye los puertos si son dinámicos):

```powershell
Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -LocalPort 8000,8100,8200,8300 |
    Select-Object LocalPort,OwningProcess
```

Los PID de Chat (8000), Gateway (8100) y los simuladores (8300) se mantienen. El del servidor (8200) cambia al reiniciarlo y es el único que queda tras cerrar el lanzador.

## Prueba automática con proceso externo

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/integration/test_dev.py
```

La prueba usa peticiones HTTP del chat y una copia temporal del registro. No modifica el código de trabajo ni abre el IDE. No sustituye la comprobación manual de la interfaz y los puntos de interrupción.
