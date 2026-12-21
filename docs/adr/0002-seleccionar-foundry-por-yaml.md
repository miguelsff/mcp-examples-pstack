# Seleccionar Foundry simulado o real mediante YAML

Con `llm.provider: mock`, el Host y el MCP Server usan el mismo proceso de [simuladores](../../mocks/README.md). Así se puede probar la conversación y el resumen sin internet, Docker ni credenciales de nube. Un fallo del simulador nunca redirige datos a un servicio externo.

## Escenarios de conversación

[scenarios.yaml](../../mocks/scenarios.yaml) define las frases de inicio y las lecturas iniciales. El simulador entrega los escenarios al Host. El Host compara la frase que el cliente escribe o envía desde un botón. Si no coincide, ofrece los ejemplos disponibles sin invocar herramientas. Una respuesta a una aclaración, como «S/ 35», continúa el caso en curso.

El [flujo del Host](../../mcp-host/src/mcp_host/features/duplicate_charge/review.py) admite solo lecturas permitidas por el catálogo de la sesión. Reserva `verify_payment` y `summarize_case` para después de elegir el par. El escenario no concede permisos ni sustituye el consentimiento. Las [políticas de OPA](0006-descubrir-herramientas-y-autorizar-por-yaml.md) se administran por separado.

### Referencias simples entre herramientas

Una referencia `${herramienta.campo}` ocupa todo el valor de un argumento y toma un campo de una lectura anterior de la misma ejecución. La [detección](0011-separar-consulta-y-deteccion.md) exige `${get_transactions.transactions}` en `transactions`. La lista conserva su tipo, aunque esté vacía. Si falta el campo o incumple el esquema, el Host detiene la secuencia antes de la siguiente llamada.

El YAML conecta datos entre pasos. El Host decide cuándo solicitar una aclaración, verificar el pago y ofrecer el registro. Con un modelo real, el [agente](../../mcp-host/src/mcp_host/features/duplicate_charge/agent.py) limita las propuestas a las lecturas admitidas en cada etapa.

## Cambio de proveedor

El [ADR 0015](0015-openai-en-demo-conectada.md) amplía esta decisión. El Host y el Server eligen su proveedor, modelo y destinos autorizados en sus respectivos YAML locales. El entorno entrega la credencial únicamente al proceso que la necesita. El Server puede prescindir del modelo si el [catálogo](0013-inicializar-dependencias-por-herramienta.md) no lo requiere.

## Comprobación

Ejecuta el caso con el simulador. Si dispones de acceso autorizado, repítelo con la misma instalación y el [proveedor real configurado](../fraud/Foundry.md). Comprueba las lecturas, el veredicto y el consentimiento. La redacción del resumen puede variar.
