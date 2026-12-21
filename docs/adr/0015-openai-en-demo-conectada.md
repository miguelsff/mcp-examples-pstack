# Activar OpenAI explícitamente en la demo conectada

Según el [ADR 0002](0002-seleccionar-foundry-por-yaml.md), el Host y el MCP Server deciden por separado en su YAML qué proveedor, modelo y destinos autorizan. La demo requiere tanto el consentimiento explícito para entregar la credencial como la autorización del componente. Una clave o una opción de la terminal por sí solas no deben activar tráfico externo. Los perfiles `local`, `test` y `prod` conservan sus restricciones.

Cada `application-connected.yaml` parte de `llm.provider: mock` y una lista de destinos autorizados vacía. Para OpenAI se exige `llm.provider: openai`, un modelo y la autorización de `api.openai.com` en `security.allowed_hosts`. El destino del adaptador es siempre `https://api.openai.com/v1/chat/completions`. No se admite sobrescribirlo con una URL arbitraria que reciba la clave.

Con `--openai`, el [lanzador](../../dev/stack.py) selecciona el perfil `connected` y entrega a cada proceso elegido su propia credencial como `OPENAI_API_KEY`. Lee `HOST_OPENAI_API_KEY` para el chat y `SERVER_OPENAI_API_KEY` para el resumen. Si falta alguna de las claves solicitadas, no inicia procesos. El Gateway, los simuladores y el archivo temporal del IDE no reciben esas claves.

Descartamos el `.env` compartido y la clave global del lanzador porque acoplaban la renovación de ambas credenciales. También retiramos las variables con las que el lanzador sustituía el proveedor y autorizaba el destino, incluso si el YAML pedía el simulador. Los puertos efímeros solo ajustan la comunicación local. Las [pruebas de arquitectura](../../tests/architecture/test_demo_configuration.py) verifican esta separación sin llamadas externas.

El modelo solo propone lecturas o selecciona una redacción verificada. Las autorizaciones y el consentimiento siguen bajo control de la aplicación. Ante un fallo no se reintenta ni se cambia de proveedor, conforme al [ADR 0014](0014-centralizar-excepciones-en-el-mcp-server.md).
