# Autenticar al cliente y delegar su identidad en dos etapas

La demo de fraude toma como referencia el [escenario de clientes de ARQ_REF_A1](../fraud/Arquitectura-MCP-Fraude.md#del-borrador-a-la-demo-local) (§2.4.2). El diseño objetivo separa el proveedor de identidad (IdP) del servidor de autorización (Auth Server). Para clientes propone un IdP federado con Auth0. En local, el CAS simulado autentica las cuentas de prueba en `/cas/login` y asume la emisión y el canje de tokens.

El entorno local reproduce dos canjes de tokens para que cada servicio reciba una credencial destinada a él sin pedir al cliente que vuelva a iniciar sesión.

1. El Host canjea el token del canal en `/cas/exchange/mcp` y obtiene un token para el servicio MCP. Lo presenta al Gateway. El Gateway y el Server validan la misma audiencia configurada.
2. Cuando una herramienta requiere datos protegidos, el MCP Server comprueba la [titularidad](0004-validar-titularidad-con-api-de-contexto.md) y canjea el token MCP en `/cas/exchange`. El nuevo token solo sirve para la API y el permiso solicitados.

Ambos canjes conservan la identidad del cliente. Cada cliente MCP respeta los permisos de su propia sesión. El agente no elige la identidad del cliente a partir del texto de la conversación.

Los perfiles `local` y `test` comparten el mismo [contrato de clientes](../../contracts/fraud/README.md). El registro de un reclamo exige el permiso `claims:create` y el consentimiento del cliente para el par de cargos elegido. El identificador devuelto acredita el registro, no una devolución.
