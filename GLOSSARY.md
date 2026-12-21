# Desarrollo de servidores MCP

El proyecto de referencia permite a cada equipo adaptar un servidor MCP a su caso de uso y probarlo en su laptop antes de desplegarlo.

## Vocabulario

**Proyecto de referencia**

Repositorio completo que el desarrollador copia para ejecutar la **demo de fraude** y adaptar el ejemplo a su propio caso de uso.

**Plantilla de MCP Server**

Base reutilizable del servidor que desarrolla cada equipo. El servidor adaptado es el único componente del **proyecto de referencia** que se despliega en desarrollo, calidad y producción.

**Arquitectura híbrida de la plantilla**

Organización que agrupa el código por herramienta y aísla las integraciones externas mediante interfaces y adaptadores. Por ejemplo, `summarize_case` solicita un resumen mediante una interfaz y el adaptador se encarga de comunicarse con el proveedor configurado.

**Entorno local de pruebas**

Conjunto de componentes que permite probar el servidor en la laptop del desarrollador. El equipo puede modificar el Host, el Gateway y los servicios simulados para sus pruebas.

**Modo demo**

Modalidad del **entorno local de pruebas** que inicia todos los componentes juntos para recorrer el ejemplo completo.

**Modo de desarrollo local**

Modalidad del **entorno local de pruebas** en la que el desarrollador inicia y depura el MCP Server desde su IDE. Puede reiniciarlo mientras el Host, el Gateway y los servicios simulados siguen activos.

**Chat del Host**

Vista del **entorno local de pruebas** donde el desarrollador conversa con el agente y observa qué herramientas utiliza. En la **demo de fraude**, el desarrollador asume el papel del **cliente BCP**.

**Panel de trazabilidad del chat**

Vista del **Chat del Host** donde el desarrollador sigue el recorrido de una petición y consulta el resultado y la duración de cada paso sin exponer credenciales ni datos sensibles.

**MCP Inspector**

Herramienta oficial externa y opcional para descubrir las herramientas autorizadas, consultar sus parámetros, invocarlas manualmente y revisar sus respuestas.

**CAS simulado**

Servicio de autorización del **entorno local de pruebas** que emite y canjea credenciales temporales. Permite probar los permisos de cada cliente con identidades ficticias.

**Foundry simulado**

Servicio del **entorno local de pruebas** que imita las respuestas de un modelo para que el equipo pueda probar su integración mientras se tramita el acceso a Foundry.

**Escenario de conversación**

Configuración de **Foundry simulado** que asocia una o varias frases de inicio con la misma secuencia de herramientas. El desarrollador puede escribir una de esas frases o seleccionarla en el **Chat del Host**.

**Herramienta determinística**

Herramienta cuyo cálculo devuelve el mismo resultado al recibir los mismos datos y reglas. En la **demo de fraude**, comparar una lista fija de movimientos con una ventana de 60 segundos permite demostrar este comportamiento.

**Anotaciones de herramienta**

Indicaciones que el servidor MCP publica para describir una herramienta y sus posibles efectos. El Gateway y el servidor comprueban los permisos de cada solicitud independientemente de estas indicaciones.

**Clasificación de una herramienta**

Información interna que describe el tipo de operación, la sensibilidad de los datos y la criticidad de la herramienta. El equipo la declara en Python junto con el permiso y los controles requeridos. Las políticas de acceso en YAML determinan qué roles y aplicaciones pueden usarla en cada ambiente.

**Publicación de una herramienta en el Gateway local**

Habilitación de una herramienta registrada en el MCP Server mediante `published: true` en el YAML del Gateway. La política de OPA determina qué clientes pueden verla y ejecutarla.

**Demo de fraude**

Ejemplo de uso de la **plantilla de MCP Server** en el **entorno local de pruebas**. Según los permisos del **cliente BCP**, el recorrido puede terminar con un resumen de los cargos o con el número de **reclamo** por cobro duplicado.

**Cliente BCP**

Persona que inicia sesión en el canal simulado, conversa directamente con el agente y consulta sus propios cargos. Para registrar un **reclamo** necesita el permiso correspondiente y debe dar su consentimiento.

**Contexto de seguridad**

Información que vincula al **cliente BCP** autenticado con los productos bancarios a los que puede acceder. En la **demo de fraude** permite comprobar si una tarjeta pertenece al cliente de la sesión.

**Reclamo**

Solicitud que el banco registra con el consentimiento del **cliente BCP** para revisar un posible cobro duplicado. El número de reclamo acredita el registro de la solicitud y deja pendiente su resolución.
