# Depurar el MCP Server sin reiniciar el chat

Prepara [los cuatro entornos Python](Demo-local.md#preparar-una-sola-vez). Abre la raíz del repositorio en el IDE y ejecuta en Git Bash.

```bash
bash demo.sh dev
```

Espera **Entorno listo**. El modo `dev` inicia los simuladores, el Gateway y el Host. Comprueba también que el puerto del Server esté libre para el IDE. **Server** indica la dirección leída de sus YAML. Si un puerto está ocupado, el script indica cuál y detiene el arranque. Ambos modos usan el mismo par PEM. [Claves de prueba del CAS](Demo-local.md#claves-de-prueba-del-cas)

Con la configuración inicial, ambos componentes usan el simulador. Si eliges un proveedor externo, prepara la credencial del Host en la terminal del lanzador. El Server lee `SERVER_OPENAI_API_KEY` o `SERVER_FOUNDRY_ACCESS_TOKEN` del entorno del depurador. Si usas una copia externa de los YAML del Server, define `SERVER_CONFIG_DIR` en la terminal del lanzador para que ambos procesos usen la misma ruta. Puedes cambiar el proveedor o el modelo del Server y reiniciar solo el depurador. Si cambias la dirección del Server, vuelve a iniciar el entorno con la URL correspondiente en el YAML del Gateway. [Configurar un proveedor](Foundry.md)

1. Abre **Chat**. Ingresa como `cliente-a` con `demo-a`. Envía «Me cobraron dos veces». El chat indica que el servicio no está disponible. La sesión sigue abierta.
2. Configura estos cuatro campos del depurador de Python:

   - **Intérprete:** `mcp-server/.venv/Scripts/python.exe`.
   - **Directorio de trabajo:** la raíz del repositorio.
   - **Módulo:** `dev.server`. Aplica la configuración de arranque y ejecuta el Server en el proceso del depurador.
   - **Único argumento:** la ruta completa de **IDE** que imprime el script.

   Usa la ruta **IDE** como argumento. `server.json` contiene la ruta al PEM público y las dos credenciales de prueba del Server, una para el Gateway y otra para los simuladores. Al cerrar el lanzador se elimina este archivo temporal.

3. En [server.py](../../mcp-server/src/mcp_server/server.py), coloca un punto de interrupción en la línea que adapta `catalog.tools`, justo después de `build_catalog`. Inicia la depuración y evalúa `[tool.name for tool in catalog.tools]`. Debes ver las cinco herramientas. Continúa la ejecución antes de enviar otra solicitud.
4. En el mismo chat vuelve a escribir la frase. Comprueba en el panel de trazabilidad `Gateway · tools/list` y la ejecución de `get_transactions`. Pulsa **Registrar reclamo**. Anota el número, por ejemplo `REC-0001`.

   Pulsa **Salir**. Vuelve a entrar como `cliente-a` y solicita otra revisión. Deja la segunda propuesta sin responder. **La propuesta vence a los 120 segundos.** Reinicia el servidor y prueba la autorización antes de que venza.

5. Detén **solo** el servidor desde el IDE. En [registry.py](../../mcp-server/src/mcp_server/registry.py), retira `create_claim` de la lista de herramientas y elimina su importación. Guarda los cambios. Vuelve a depurar con la misma ruta **IDE**. Verifica las cuatro lecturas en el punto de interrupción. Continúa la ejecución.

   Sin recargar el chat, pulsa **Registrar reclamo**. Verifica en el panel **Último paso: Host · Catálogo de la sesión · Denegado** (HTTP 403).

   Si aparece **Propuesta vencida o no vigente** (HTTP 409, `proposal_stale`), el rechazo no demuestra la retirada de la herramienta. Restaura `create_claim` y su importación. Reinicia el servidor con las cinco herramientas. Solicita una propuesta nueva y repite el paso 5.

   Tras verificar la denegación del catálogo, vuelve a enviar la frase. Debe aparecer el resumen sin una propuesta de registro.

6. Detén el servidor y restaura los dos elementos que retiraste. Inícialo otra vez y continúa tras comprobar las cinco herramientas. Pulsa **Salir** e ingresa de nuevo como A para empezar otra conversación. Repite el registro del mismo par de cargos. El banco conserva el número.
7. Pulsa **Intro** en la terminal del lanzador. Comprueba que la sesión de depuración y el proceso del servidor siguen activos. Ahora detén el servidor en el IDE. El lanzador elimina los archivos temporales al cerrar el entorno. En el próximo arranque usa la nueva ruta **IDE**.

Para contrastar los procesos antes y después de cada reinicio, usa el siguiente comando en PowerShell con los puertos anunciados.

```powershell
Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -LocalPort 8000,8100,8200,8300 |
    Select-Object LocalPort,OwningProcess
```

Los PID de Chat (8000), Gateway (8100) y los simuladores (8300) se mantienen. El del servidor (8200) cambia al reiniciarlo y es el único que queda tras cerrar el lanzador.

## Prueba automática con proceso externo

```text
./mcp-host/.venv/Scripts/python.exe -m pytest -q -c mcp-host/pyproject.toml tests/integration/test_dev.py
```

En la copia temporal, la prueba retira la carpeta de `create_claim`, su importación y su entrada del registro. Después del cierre del script, una petición sin credenciales debe recibir HTTP 401 del Server externo. Las pruebas también comprueban el uso del par PEM existente y la entrega de credenciales externas por el entorno del depurador. Pytest simula el arranque desde el IDE mediante un proceso separado.

## Comprobación interactiva del IDE

21 de diciembre de 2026, Windows, CPython 3.13.14, VS Code 1.151.1 y Python Debugger 2026.6.0. Recorrido asistido en una copia limpia, con el depurador real y el chat en Chromium automatizado. No es una ejecución de pytest ni una repetición humana independiente.

| Paso | Resultado observado |
| --- | --- |
| Sin Server | El chat mostró la indisponibilidad (503) y conservó la sesión. |
| Inicio desde el IDE | En el punto de interrupción aparecieron cinco herramientas. El chat volvió a descubrir el catálogo, ejecutó `get_transactions` y registró `REC-0001`. |
| Retirada de `create_claim` | Cuatro lecturas en el depurador. La propuesta aún vigente se rechazó por catálogo (403, no 409). La siguiente consulta produjo un resumen sin oferta de registro. |
| Restauración | Volvieron las cinco herramientas. El mismo par conservó `REC-0001`. |
| Cierre del lanzador | Solo el Server del IDE siguió escuchando. Respondió 401 sin credenciales hasta detenerlo desde el IDE. |

Los PID de escucha del chat (30912), Gateway (45300) y simuladores (51576) se mantuvieron durante los reinicios. Solo cambió el del Server: 53636 → 56536 → 69288. Al repetir el recorrido compara la continuidad de tus propios PID, no sus valores con los del ensayo.
