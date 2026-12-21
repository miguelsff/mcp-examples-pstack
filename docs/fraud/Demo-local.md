# Probar la demo sin conexión

En Windows, abre Git Bash o Windows PowerShell en la raíz del repositorio. La demo usa Python 3.13 y cuatro entornos separados. No necesita Docker, un modelo descargado, credenciales de nube ni MCP Inspector.

Para iniciar y detener solo el MCP Server desde tu IDE, [usa el modo de desarrollo](Depurar-servidor.md).

## Preparar una sola vez

Con [uv](https://docs.astral.sh/uv/) y Python 3.13 instalados, ejecuta estas líneas en cualquiera de las dos terminales. Esta es la única fase que puede descargar paquetes. Si la caché ya está completa, añade `--offline` a cada línea.

```text
uv sync --locked --python 3.13 --project mocks
uv sync --locked --python 3.13 --project mcp-server
uv sync --locked --python 3.13 --project mcp-gateway
uv sync --locked --python 3.13 --project mcp-host
```

## Arrancar y probar las dos sesiones

Desconecta internet. En **Git Bash** y en **PowerShell** se usa la misma entrada:

```text
./mcp-server/.venv/Scripts/python.exe -m dev demo
```

1. Espera a que aparezca **Demo lista**. Abre la dirección de **Chat** (por defecto, [http://127.0.0.1:8000/](http://127.0.0.1:8000/)). Usa exactamente ese origen.
2. Abre en un editor local el archivo temporal indicado en **Cuentas**. Contiene las contraseñas ficticias de este arranque. No compartas el archivo ni copies sus valores en comandos, registros o capturas.
3. Ingresa como `cliente-a`. Escribe «Me cobraron dos veces». Comprueba el resumen y pulsa **Registrar reclamo**. El primer registro muestra `REC-0001` y queda en revisión. No implica un abono.
4. Pulsa **Salir** e ingresa como `cliente-b`. Elige «Tengo un cobro duplicado» y responde «S/ 35». El resumen indica que son compras distintas. No se ofrece el registro.
5. En la terminal pulsa **Intro** o **Ctrl+C**. El lanzador detiene sus cuatro procesos y elimina el directorio temporal. Al iniciar de nuevo se generan otras contraseñas y el banco simulado vuelve a su estado inicial. Repite los pasos en la otra terminal.

Con la configuración local inicial, el Host habla con el Gateway en `8100/tools` y el Gateway con el Server en `8200/mcp`. CAS, OPA, banco, pagos y [Foundry simulado](Foundry.md) comparten el puerto 8300. Todos usan `127.0.0.1`. Si un puerto ya está en uso, no cierres procesos ajenos: añade `--dynamic-ports` al comando y usa las direcciones que anuncie.

## Verificar el recorrido con pytest

Con los cuatro entornos preparados:

```text
./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/integration/test_demo.py
```

La prueba usa la API HTTP del chat con sesiones independientes. Comprueba el registro, el resumen, el cierre, la supervivencia de otro proceso y un segundo arranque. Durante la prueba se restringen las conexiones y resoluciones de nombres de Python al loopback y se contrastan los destinos TCP de las solicitudes con los servicios anunciados. La instrumentación se limita al lanzador y sus hijos; no cambia el cortafuegos del equipo ni simula un navegador.
