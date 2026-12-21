## Agent skills

### Issue tracker

Trabaja en local por defecto. Si el cambio cabe en una sesión, impleméntalo con las pruebas acordadas sin crear fichas. Si requiere varias sesiones, guarda la especificación y las tareas en Markdown bajo `.scratch/` según la [guía de seguimiento local](docs/agents/issue-tracker.md).

Usa rutas relativas e identificadores funcionales en el código, los contratos, las pruebas y la documentación. Omite cuentas personales, rutas de usuario y direcciones de alojamiento del proyecto. Cualquier publicación o sincronización requiere una petición explícita del usuario.

### Triage labels

Al clasificar un ticket, usa uno de los cinco estados de [triage](docs/agents/triage-labels.md).

### Domain docs

El proyecto comparte un glosario y un registro de decisiones. Antes de explorar el dominio o proponer cambios, consulta [la guía de dominio](docs/agents/domain.md).

### Antes de implementar

Identifica los ADR aplicables por número y título. Si el cambio introduce otra fuente de configuración, traslada una responsabilidad o exige una excepción, detente antes de editar. Explica la discrepancia y pide aprobación explícita. Registra la decisión acordada y cubre el comportamiento con una prueba que falle antes de corregirlo.

### Evitar sobreingeniería

Antes de añadir una opción, una capa o una dependencia, identifica el caso actual que la necesita. Si la solución existente lo cubre, reutilízala. Conserva las validaciones de seguridad al simplificar.

Cuando se repita un error, intenta eliminarlo por diseño. Si sigue siendo posible, prioriza los tipos, luego un linter o un control de arquitectura y después una prueba de comportamiento. Comprueba que el control detecta el error original. Reserva las instrucciones para decisiones que exigen criterio.

| Decisión | Qué la comprueba |
| --- | --- |
| Cada componente reúne sus secciones en un único `settings.py`. | [Prueba de estructura](tests/architecture/test_settings_layout.py) |
| El paquete y `load_settings()` usan la misma clase `Settings`, sin subclases por herramienta o perfil. | `@final` y las pruebas de [Server](mcp-server/tests/config/test_server_settings.py), [Host](mcp-host/tests/config/test_host_settings.py) y [Gateway](mcp-gateway/tests/config/test_gateway_settings.py) |
| El simulador funciona sin opciones de otros proveedores. El Server exige solo los recursos de las herramientas registradas. | `test_simulation_needs_no_other_provider_options` en Host y Server y [pruebas de arranque](tests/fraud/test_startup.py) |
| El proveedor y los puertos de Host, Gateway y Server se configuran en sus YAML locales. | `test_demo_has_no_connected_profile`, `test_credentials_follow_each_local_yaml` y la [prueba de puertos](tests/integration/test_demo.py). |
| `demo.sh` es la única entrada que inicia el entorno local. Sus opciones se limitan a los modos demo y `dev`. | [Pruebas de las opciones y el lanzador](tests/integration/test_demo.py). |
| La demo y `dev` usan las mismas dos contraseñas ficticias y las mismas cinco credenciales de prueba. Cada credencial entre servicios pertenece a un solo enlace. | `test_demo_credentials_are_fixed_and_scoped` y la [prueba de reinicio de la demo](tests/integration/test_demo.py). |

### Configuración de la demo

- Usa `demo.sh` solo para la demo y la depuración local. El MCP Server desplegado arranca directamente con sus YAML y las credenciales provistas por el entorno, según el [ADR 0001](docs/adr/0001-desplegar-solo-el-mcp-server.md).
- Cada componente decide en su propio YAML el proveedor, el modelo y los destinos autorizados. El lanzador selecciona el perfil y coordina los puertos locales. No sobrescribas esas decisiones desde el lanzador, ni siquiera con variables de entorno. Consulta los [ADR 0002](docs/adr/0002-seleccionar-foundry-por-yaml.md) y [0015](docs/adr/0015-openai-en-demo-conectada.md).
- Inyecta las credenciales externas por proceso y solo en los consumidores seleccionados. No crees ni leas un `.env` compartido en la raíz. Mantén los secretos fuera del YAML, de los argumentos y de los registros.
- Si cambias el lanzador, la configuración o la entrega de credenciales, ejecuta desde la raíz `./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/architecture/test_demo_configuration.py tests/architecture/test_settings_layout.py`. Comprueba también la demo sin red externa según la [matriz de cumplimiento](docs/Matriz-de-cumplimiento-MCP.md#repetir-las-pruebas).
