# Seleccionar Foundry simulado o real mediante YAML

El Host y el MCP Server consumen por HTTP el mismo simulador de Foundry en `mocks`. El simulador ofrece respuestas predefinidas y configurables para que el Host pruebe la selección de herramientas y el Server pruebe la generación del resumen del reclamo. Así se puede comprobar la integración de ambos componentes mientras se gestiona el acceso al servicio real.

## Escenarios de conversación

Cada equipo podrá configurar en YAML los mensajes de prueba y la secuencia de herramientas que Foundry simulado propondrá al Host. Así podrá probar una herramienta ya registrada y autorizada desde el chat sin modificar el código del simulador.

El Host ejecutará las llamadas MCP a través del Gateway. Los resultados procederán de las herramientas y de los servicios de prueba que consulten. El escenario no concede permisos ni sustituye el consentimiento del cliente. Las [políticas de OPA](0006-descubrir-herramientas-y-autorizar-por-yaml.md) se administran por separado.

Los escenarios pertenecen al simulador local. Al seleccionar Foundry real, el Host usará las respuestas del modelo configurado.

### Inicio de una conversación simulada

Cada escenario tendrá un nombre y una lista de frases de inicio en `messages`. El chat mostrará botones con esas frases a partir de la configuración. La misma frase, escrita a mano o elegida desde su botón, inicia el mismo escenario al enviarse.

Si el mensaje inicial no coincide con un escenario, el chat indicará que está en modo simulado y ofrecerá los ejemplos disponibles. Ese mensaje no provocará llamadas a herramientas ni al proveedor real.

Cuando el Host esté esperando una aclaración, el módulo del caso de uso interpretará la respuesta dentro de la conversación en curso. Las frases de inicio se usan para elegir el escenario al comenzar, de modo que una respuesta como «S/ 35» pueda continuar la revisión de fraude.

### Referencias simples entre herramientas

El escenario podrá usar `${herramienta.campo}` como valor de un argumento. La referencia toma un campo de la respuesta de una herramienta que ya terminó correctamente en la misma ejecución. Se conserva el tipo del dato. Por ejemplo, `${get_transactions.transactions}` entrega a `detect_duplicates` la lista de movimientos, sin convertirla en texto.

Si la referencia apunta a un campo ausente o el valor incumple el esquema de entrada, la ejecución se detiene antes de invocar la herramienta siguiente. Una lista vacía es un resultado válido cuando el esquema la admite.

El YAML conecta datos entre pasos. Un módulo Python del Host específico de cada caso de uso decide cómo continuar según los resultados. En la [demo de fraude](../fraud/Arquitectura-MCP-Fraude.md), ese módulo determina cuándo pedir una aclaración al cliente antes de verificar un pago. Cada equipo puede sustituirlo sin alterar el simulador ni las partes comunes del Host.

El módulo aplica las mismas reglas de conversación con Foundry simulado y real. El YAML del simulador queda libre de condicionales y bucles. La [detección de duplicados](0011-separar-consulta-y-deteccion.md) sigue siendo una herramienta del MCP Server.

## Cambio de proveedor

Una vez habilitados la conectividad y el acceso al servicio real, cada componente debe poder cambiar de destino únicamente mediante su YAML. El proveedor, el endpoint y el despliegue del modelo se configuran allí. Las credenciales permanecen fuera del YAML versionado.

La demo predeterminada debe funcionar sin internet, Docker ni credenciales de Foundry. El uso del servicio real requiere una selección explícita. Un fallo del simulador nunca debe enviar datos al servicio real.

## Comprobación

Con la misma versión instalada del componente, ejecutar el caso contra el simulador y, cuando se disponga de acceso, contra el servicio real. Entre ambas ejecuciones solo debe cambiar el YAML. Verificar que el componente procesa la respuesta esperada en ambos casos, aunque el texto generado difiera.
