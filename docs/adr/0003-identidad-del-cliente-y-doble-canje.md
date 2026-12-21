# Autenticar al cliente y delegar su identidad en dos etapas

Para UC-FRAUD-001 adoptamos el escenario de la sección 2.4.2 del borrador ARQ_REF_A1 en el que el agente se ejecuta en una aplicación propia. En la demo, el cliente BCP inicia sesión una sola vez en el canal simulado y conversa directamente con el agente. El Host local ejecuta el agente y [Foundry simulado o real](0002-seleccionar-foundry-por-yaml.md) proporciona el modelo.

El entorno local reproduce dos canjes de tokens para que cada servicio reciba una credencial destinada a él sin pedir al cliente que vuelva a iniciar sesión.

1. El Host canjea el token del canal ante el servicio de autorización y obtiene un token destinado al MCP Server. Lo presenta al invocar el servidor a través del AI Gateway.
2. Cuando una herramienta necesita consultar o modificar datos en una API de negocio, el MCP Server canjea su token ante el servicio de autorización y obtiene otro destinado a esa API.

Ambos canjes conservan la identidad del cliente. Cada cliente MCP respeta los permisos de su propia sesión. El agente no elige la identidad del cliente a partir del texto de la conversación.

Los perfiles `local` y `test` comparten el mismo [contrato de clientes](../../contracts/fraud/README.md). El registro de un reclamo exige el permiso `claims:create` y el consentimiento del cliente para el par de cargos elegido. El identificador devuelto acredita el registro, no una devolución.
