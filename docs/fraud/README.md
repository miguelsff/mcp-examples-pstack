# UC-FRAUD-001 · Base para investigar un cobro duplicado

La PR-01 deja listos la configuración por aplicación, los cuatro entornos y el contrato de integración. En esta etapa puedes comprobar cómo se carga cada perfil y qué datos acepta cada herramienta. El acceso web y el extorno real de la simulación se prueban cuando existan los servicios.

## Probar los contratos de fraude con Python

Desde la raíz del repositorio, con el entorno de Python 3.13 de `mcp-host` activo y sus dependencias de prueba instaladas, ejecuta el mismo comando en Bash o PowerShell.

```sh
python -m pytest -q -c mcp-host/pyproject.toml tests/contracts
```

Estas pruebas comprueban los contratos y ejemplos de fraude sin levantar servicios. La verificación de los entornos y de la configuración de cada aplicación se describe a continuación.

## Verificar los cuatro entornos en Windows sin conexión

Usar PowerShell desde la raíz del repositorio con Python 3.13 y uv. Cada proyecto mantiene su propio entorno. No se necesita Docker, Ollama ni una cuenta de nube.

Si los paquetes ya están en la caché local, ejecutar directamente el verificador.

```powershell
.\tests\contracts\verify-foundation.ps1
```

La ejecución valida los locks, sincroniza los entornos sin descargar paquetes, prueba la configuración de cada aplicación y comprueba el contrato. El parámetro `-Doctor` solo revisa los locks y los entornos preparados. Una prueba fallida detiene la ejecución.

Si una máquina aún carece de dependencias, prepararla antes de desconectarla. En una máquina sin internet se requiere una caché de uv compatible ya disponible. Para una máquina de preparación con acceso a los paquetes, usar lo siguiente una sola vez.

```powershell
foreach ($app in 'mcp-host', 'mcp-gateway', 'mcp-server', 'mocks') {
    uv sync --locked --project $app --python 3.13
    if ($LASTEXITCODE -ne 0) { throw "Falló la preparación de $app" }
}
```

La prueba en vivo carga los tres lectores desde el entorno del Host para contrastarlos en el mismo proceso. Las pruebas unitarias corren en el entorno de cada aplicación. La medición de cada muestra incluye volver a leer y validar las configuraciones de las tres aplicaciones. Excluye el inicio del intérprete y cinco calentamientos. El límite de diseño es un p95 de 150 ms sobre 30 muestras. El commit base `cbd8de2` carece de estos tres lectores.

## Componentes

| Carpeta | Función prevista | Estado al cerrar PR-01 |
| --- | --- | --- |
| [mcp-host](../../mcp-host/README.md) | FastAPI, agente y cliente FastMCP en 8000 | Configuración y pruebas |
| [mcp-gateway](../../mcp-gateway/README.md) | Simulación de APIM en 8100/tools | Configuración y pruebas |
| [mcp-server](../../mcp-server/README.md) | Siete herramientas en 8200/mcp | Configuración y pruebas |
| `mocks` | CAS, OPA, banco en memoria, pagos y mensajes en 8300 | Dependencias listas. Los ejemplos anteriores se conservan |
| [contracts/fraud](../../contracts/fraud/README.md) | Esquemas, matriz de permisos y ejemplos ficticios | Contratos de prueba. El catálogo en ejecución se registrará en Python |

## Decisiones cerradas

- Cada paquete lee `APP_PROFILE`. La precedencia es entorno, YAML del perfil, YAML base y valores predeterminados. No se carga `.env`. En local y test solo se admiten destinos de loopback.
- El perfil de test fuerza el proveedor simulado. Para la demo local se fijan `HOST_LLM__PROVIDER=mock` y `SERVER_LLM__PROVIDER=mock`. El grupo opcional `foundry` queda fuera de la instalación predeterminada.
- Para producción, cada aplicación exige una lista JSON de destinos permitidos en su propia variable `SECURITY__ALLOWED_HOSTS` con prefijo. Una dirección HTTPS que falte en esa lista bloquea el inicio. Los valores de prueba usan dominios ficticios y no abren conexiones.
- La clienta acepta el registro del reclamo. El Host acredita el consentimiento con CAS mediante `/cas/consents` y una referencia privada. Solo el panel del asesor puede pedir un permiso de extorno. CAS conserva `approval_ref` en el canje. El banco debe consumir esa referencia de manera atómica y deduplicar por cargo. La matriz define la conducta que se implementará en PR-02 a PR-05.
- Los locks de Host y Server cubren Windows. La caché de preparación no tenía los paquetes de sistema de Linux. La versión de caio conserva los metadatos del paquete 0.9.25 para resolver sin red. PR-08 deberá ampliar plataformas y validar locks en el agente remoto antes de construir imágenes para Linux. Las dependencias de Playwright y Chromium se preparan con la interfaz en PR-06.

## Continuar en un chat nuevo

La [arquitectura](Arquitectura-MCP-Fraude.md), el [diseño del Server](MCP-Server-Fraude.md) y el [flujo de autorización](Autenticacion-MCP-Offline.md) son referencias de diseño. Las decisiones anteriores y los archivos de `contracts/fraud/` precisan la primera entrega. Los ejemplos históricos conservan su propio catálogo.

Después de integrar PR-01, las ramas PR-02, PR-03 y PR-04 pueden partir de esa misma revisión en paralelo. La PR-05 reunirá los tres componentes. La PR-06 entregará la pantalla y la PR-07 comprobará el flujo de extremo a extremo. PR-08 es opcional y necesita autorización independiente.

El verificador del proyecto usa el mismo comando de PowerShell. Las guías de FastAPI, el cliente FastMCP y el diseño de servidores MCP sirven para los próximos cambios. La guía de Docker solo corresponde al despliegue remoto. Ninguna de ellas es una dependencia de la aplicación.
