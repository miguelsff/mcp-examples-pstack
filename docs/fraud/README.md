# UC-FRAUD-001 · Investigar un cobro duplicado

El cliente A puede registrar un reclamo con consentimiento. El cliente B termina al recibir el resumen. El [contrato de fraude](../../contracts/fraud/README.md) contiene los permisos y ejemplos ficticios. El número del reclamo no acredita una devolución.

1. [Instala los entornos y ejecuta la demo](Demo-local.md) en Git Bash.
2. [Depura el Server](Depurar-servidor.md) o [prueba el catálogo sin abrir el chat](Inspector.md).
3. [Cambia el destino del modelo](Foundry.md) si necesitas probar otra configuración autorizada.
4. [Sustituye el ejemplo](../Adaptar-servidor.md) y [repite las pruebas](../Matriz-de-cumplimiento-MCP.md).

## Componentes locales

| Carpeta | Función | Puerto predeterminado |
| --- | --- | --- |
| [mcp-host](../../mcp-host/README.md) | Chat, agente y cliente MCP | 8000 |
| [mcp-gateway](../../mcp-gateway/README.md) | Acceso a las herramientas autorizadas por `/tools` | 8100 |
| [mcp-server](../../mcp-server/README.md) | Cinco herramientas registradas en Python por `/mcp` | 8200 |
| [mocks](../../mocks/README.md) | CAS, OPA, banco en memoria, pagos y Foundry simulado | 8300 |

La [arquitectura vigente](Arquitectura-MCP-Fraude.md) describe la consulta, la detección, la verificación y el registro.

## Diagnosticar la configuración

En ambos intérpretes de comandos, desde la raíz y con los cuatro entornos preparados:

```text
./mcp-host/.venv/Scripts/python.exe -m pytest -q -c mcp-host/pyproject.toml tests/contracts
./mcp-host/.venv/Scripts/python.exe tests/contracts/check_profiles.py
```

La primera orden comprueba ejemplos y contratos. La segunda compara la configuración de las tres aplicaciones y mide el tiempo de lectura. Espera pruebas aprobadas y un percentil 95 de 150 ms como máximo.

En PowerShell también puedes ejecutar `.\tests\contracts\verify-foundation.ps1 -Doctor` para comprobar las versiones fijadas y los entornos sin descargarlos. Sin `-Doctor`, el verificador sincroniza la caché local con los entornos y ejecuta las comprobaciones de configuración y contratos.

El Host, el Gateway y el Server leen `APP_PROFILE`. Las variables del propio proceso prevalecen sobre el YAML del perfil, el YAML base y los valores predeterminados. Por eso el [lanzador de la demo](../adr/0015-openai-en-demo-conectada.md) filtra el entorno y deja el proveedor y los destinos autorizados en manos de cada componente. El lanzador entrega a cada consumidor únicamente la credencial que solicita su configuración local. No se carga `.env`. En `local`, el Host y el Server leen su propio `application-local.yaml`. Solo el [modelo seleccionado](Foundry.md) puede usar un destino externo autorizado. `test` solo admite el simulador y destinos de loopback. El grupo opcional `foundry` no forma parte de la instalación predeterminada.

Los archivos de dependencias fijan versiones para Windows. La validación local no cubre Linux ni un despliegue corporativo.
