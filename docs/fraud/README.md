# UC-FRAUD-001 · Investigar un cobro duplicado

El cliente A puede registrar un reclamo con consentimiento. El cliente B termina al recibir el resumen. El [contrato de fraude](../../contracts/fraud/README.md) contiene los permisos y ejemplos ficticios. El número del reclamo no acredita una devolución.

[Ejecuta la demo sin conexión](../../README.md#ejecutar-la-demo-sin-conexión) y [prueba ambas cuentas](Demo-local.md#cuentas-de-demo). El [diagrama de arquitectura](../../README.md#arquitectura-local) muestra los cuatro procesos. La [secuencia de la investigación](Arquitectura-MCP-Fraude.md#cómo-se-investiga-un-cobro) explica cuándo se puede escribir.

## Guías opcionales

- [Revisar puertos y trazas](Demo-local.md) o [depurar solo el Server](Depurar-servidor.md).
- [Entender las reglas de detección](Ejemplo-deteccion-deterministica.md) y la [arquitectura de fraude](Arquitectura-MCP-Fraude.md).
- [Consultar el catálogo con Inspector](Inspector.md) o [cambiar de proveedor de modelo](Foundry.md).
- [Ejecutar las pruebas de la plantilla](../Matriz-de-cumplimiento-MCP.md) o [adaptar una copia](../Adaptar-servidor.md).

## Comprobar la configuración de referencia

Desde la raíz, con los cuatro entornos preparados, ejecuta estas órdenes en Git Bash o PowerShell.

```text
./mcp-host/.venv/Scripts/python.exe -m pytest -q -c mcp-host/pyproject.toml tests/contracts
./mcp-host/.venv/Scripts/python.exe tests/contracts/check_profiles.py
```

La primera orden comprueba ejemplos y contratos. La segunda comprueba los YAML del repositorio con el simulador y los puertos 8000, 8100 y 8200. Descarta las variables de configuración de cada componente, incluidos `HOST_CONFIG_DIR` y `SERVER_CONFIG_DIR`. Mide el tiempo de lectura. Espera pruebas aprobadas y un percentil 95 de 150 ms como máximo.

En PowerShell también puedes ejecutar `.\tests\contracts\verify-foundation.ps1 -Doctor` para comprobar las versiones fijadas y los entornos sin descargarlos. Sin `-Doctor`, el verificador sincroniza la caché local con los entornos y ejecuta las comprobaciones de configuración y contratos.

En un arranque directo, el Host, el Gateway y el Server leen `APP_PROFILE`. Las variables del propio proceso prevalecen sobre el YAML del perfil, el YAML base y los valores predeterminados. Por eso el [lanzador de la demo](../adr/0015-openai-en-demo-conectada.md) filtra el entorno y deja el proveedor y los destinos autorizados en manos de cada componente. El lanzador entrega a cada consumidor únicamente la credencial que solicita su configuración local. No se carga `.env`. En `local`, el Host y el Server leen su propio `application-local.yaml`. Solo el [modelo seleccionado](Foundry.md) puede usar un destino externo autorizado. `test` solo admite el simulador y destinos de loopback. El grupo opcional `foundry` no forma parte de la instalación predeterminada.

Los archivos de dependencias fijan versiones para Windows. La validación local no cubre Linux ni un despliegue corporativo.
