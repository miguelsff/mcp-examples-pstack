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

### Configuración de la demo

- Cada componente decide en su propio YAML el proveedor, el modelo y los destinos autorizados. El lanzador selecciona el perfil y coordina los puertos locales. No sobrescribas esas decisiones desde el lanzador, ni siquiera con variables de entorno. Consulta los [ADR 0002](docs/adr/0002-seleccionar-foundry-por-yaml.md) y [0015](docs/adr/0015-openai-en-demo-conectada.md).
- Inyecta las credenciales externas por proceso y solo en los consumidores seleccionados. No crees ni leas un `.env` compartido en la raíz. Mantén los secretos fuera del YAML, de los argumentos y de los registros.
- Si cambias el lanzador, la configuración o la entrega de credenciales, ejecuta desde la raíz `./mcp-server/.venv/Scripts/python.exe -m pytest -q -c mcp-server/pyproject.toml tests/architecture/test_demo_configuration.py`. Comprueba también la demo sin red externa según la [matriz de cumplimiento](docs/Matriz-de-cumplimiento-MCP.md#repetir-las-pruebas).
