# Depurar el MCP Server sin reiniciar el chat

Prepara [los cuatro entornos Python](Demo-local.md#preparar-una-sola-vez). Abre la raíz del repositorio en el IDE y ejecuta en Git Bash o PowerShell:

```text
./mcp-server/.venv/Scripts/python.exe -m dev dev
```

El primer `dev` identifica el módulo Python y el segundo selecciona el modo de desarrollo. Espera **Entorno listo**. El lanzador controla los simuladores, el Gateway y el Host. **Server** indica la dirección que usará el servidor. Todavía no está escuchando. Si un puerto está ocupado, añade `--dynamic-ports` y usa las direcciones anunciadas.

1. Abre **Chat**. Ingresa como `cliente-a` con la contraseña del archivo local de **Cuentas**. Envía «Me cobraron dos veces». El chat indica que el servicio no está disponible. La sesión sigue abierta.
2. Configura estos cuatro campos del depurador de Python:

   - **Intérprete:** `mcp-server/.venv/Scripts/python.exe`.
   - **Directorio de trabajo:** la raíz del repositorio.
   - **Módulo:** `dev.server`.
   - **Único argumento:** la ruta completa de **IDE** que imprime el lanzador.

   Pasa la ruta, no el contenido. El archivo contiene credenciales efímeras del servidor. No lo compartas ni lo guardes en el proyecto. No uses el archivo de **Cuentas** como argumento.

3. En [server.py](../../mcp-server/src/mcp_server/server.py), coloca un punto de interrupción en la línea que adapta `catalog.tools`, justo después de `build_catalog`. Inicia la depuración y evalúa `[tool.name for tool in catalog.tools]`. Debes ver las cinco herramientas. Continúa la ejecución antes de enviar otra solicitud.
4. En el mismo chat vuelve a escribir la frase. Comprueba en el panel de trazabilidad `Gateway · tools/list` y la ejecución de `get_transactions`. Pulsa **Registrar reclamo**. Anota el número, por ejemplo `REC-0001`.

   Pulsa **Salir**. Vuelve a entrar como `cliente-a` y solicita otra revisión. Deja la segunda propuesta sin responder. **La propuesta vence a los 120 segundos.** Reinicia el servidor y prueba la autorización antes de que venza.

5. Detén **solo** el servidor desde el IDE. En [registry.py](../../mcp-server/src/mcp_server/registry.py), retira `create_claim` de la lista de herramientas y elimina su importación. Guarda los cambios. Vuelve a depurar con la misma ruta **IDE**. Verifica las cuatro lecturas en el punto de interrupción. Continúa la ejecución.

   Sin recargar el chat, pulsa **Registrar reclamo**. Verifica en el panel **Último paso: Host · Catálogo de la sesión · Denegado** (HTTP 403).

   Si aparece **Propuesta vencida o no vigente** (HTTP 409, `proposal_stale`), el rechazo no demuestra la retirada de la herramienta. Restaura `create_claim` y su importación. Reinicia el servidor con las cinco herramientas. Solicita una propuesta nueva y repite el paso 5.

   Tras verificar la denegación del catálogo, vuelve a enviar la frase. Debe aparecer el resumen sin una propuesta de registro.

6. Detén el servidor y restaura los dos elementos que retiraste. Inícialo otra vez y continúa tras comprobar las cinco herramientas. Pulsa **Salir** e ingresa de nuevo como A para empezar otra conversación. Repite el registro del mismo par de cargos. El banco conserva el número.
7. Pulsa **Intro** en la terminal del lanzador. Comprueba que la sesión de depuración y el proceso del servidor siguen activos. Ahora detén el servidor en el IDE. El lanzador elimina los archivos temporales al cerrar el entorno. En el próximo arranque usa la nueva ruta **IDE**.

Para contrastar los procesos antes y después de cada reinicio, ejecuta en PowerShell (sustituye los puertos si son dinámicos):

```powershell
Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -LocalPort 8000,8100,8200,8300 |
    Select-Object LocalPort,OwningProcess
```

Los PID de Chat (8000), Gateway (8100) y los simuladores (8300) se mantienen. El del servidor (8200) cambia al reiniciarlo y es el único que queda tras cerrar el lanzador.

## Prueba automática con proceso externo

```text
./mcp-host/.venv/Scripts/python.exe -m pytest -q -c mcp-host/pyproject.toml tests/integration/test_dev.py
```

Espera tres casos aprobados. En la copia temporal, la prueba retira la carpeta de `create_claim`, su importación y su entrada del registro. Después del cierre del lanzador, una petición sin credenciales debe recibir HTTP 401 del Server externo. Comprobar solo que el puerto está abierto no identifica al servicio. Pytest no abre el IDE ni cambia tu código.

## Comprobación interactiva del IDE

21 de diciembre de 2026, revisión `bd35814`, Windows, CPython 3.13.14, VS Code 1.151.1 y Python Debugger 2026.6.0. Recorrido asistido en una copia limpia, con el depurador real y el chat en Chromium automatizado. No es una ejecución de pytest ni una repetición humana independiente.

| Paso | Resultado observado |
| --- | --- |
| Sin Server | El chat mostró la indisponibilidad (503) y conservó la sesión. |
| Inicio desde el IDE | En el punto de interrupción aparecieron cinco herramientas. El chat volvió a descubrir el catálogo, ejecutó `get_transactions` y registró `REC-0001`. |
| Retirada de `create_claim` | Cuatro lecturas en el depurador. La propuesta aún vigente se rechazó por catálogo (403, no 409). La siguiente consulta produjo un resumen sin oferta de registro. |
| Restauración | Volvieron las cinco herramientas. El mismo par conservó `REC-0001`. |
| Cierre del lanzador | Solo el Server del IDE siguió escuchando. Respondió 401 sin credenciales hasta detenerlo desde el IDE. |

Los PID de escucha del chat (30912), Gateway (45300) y simuladores (51576) se mantuvieron durante los reinicios. Solo cambió el del Server: 53636 → 56536 → 69288. Al repetir el recorrido compara la continuidad de tus propios PID, no sus valores con los del ensayo.
