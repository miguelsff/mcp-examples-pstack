# Mantener separadas la consulta de movimientos y la detección de duplicados

La demo UC-FRAUD-001 conserva dos herramientas MCP con responsabilidades distintas, en línea con las categorías de consulta y análisis del apartado 2.6.3 del borrador ARQ_REF_A1.

- `get_transactions` consulta al banco los movimientos autorizados del cliente. Un cliente MCP puede invocarla por separado para consultar los últimos movimientos. El chat simulado reconoce las [frases de inicio configuradas](../../mocks/scenarios.yaml).
- `detect_duplicates` analiza los movimientos recibidos mediante reglas de Python. Con los mismos datos y la misma ventana de tiempo reproduce el resultado sin consultar al banco ni al modelo.

## Consecuencias

Investigar un cobro duplicado requiere dos llamadas MCP antes de verificar el pago. Aceptamos ese coste para conservar una consulta reutilizable y una herramienta determinística que se pueda probar de forma independiente. El [ejemplo de S/ 899](../fraud/Ejemplo-deteccion-deterministica.md) muestra cómo el Host usa la salida de la primera llamada como entrada de la segunda.

La detección identifica posibles coincidencias. El procesador aporta la evidencia mediante `verify_payment`. Registrar un reclamo sigue sujeto a los permisos y al consentimiento del cliente.
