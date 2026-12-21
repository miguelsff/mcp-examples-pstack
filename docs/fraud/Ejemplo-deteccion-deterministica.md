# Consulta de movimientos y detección de posibles duplicados

El cliente escribe «Me cobraron dos veces en Electro Perú». El Host utiliza [dos herramientas independientes](../adr/0011-separar-consulta-y-deteccion.md). Los datos de este ejemplo proceden de los [casos de prueba del contrato](../../contracts/fraud/examples.v1.json).

## 1. Consultar los movimientos con `get_transactions`

Para acotar la prueba al día de la compra, se pueden usar estos argumentos. Ambas fechas son opcionales.

```json
{
  "date_from": "2025-10-11",
  "date_to": "2025-10-11"
}
```

El servidor consulta al banco simulado y devuelve los movimientos autorizados. Si el cliente solo pide su historial, el recorrido termina aquí.

```json
{
  "transactions": [
    {
      "transaction_id": "MOV-1002",
      "card_id": "CARD-0001",
      "merchant_id": "MER-01",
      "merchant_name": "Electro Perú",
      "amount": "-899.00",
      "currency": "PEN",
      "posted_at": "2025-10-11T18:25:00-05:00",
      "status": "posted"
    },
    {
      "transaction_id": "MOV-1007",
      "card_id": "CARD-0001",
      "merchant_id": "MER-01",
      "merchant_name": "Electro Perú",
      "amount": "-899.00",
      "currency": "PEN",
      "posted_at": "2025-10-11T18:25:08-05:00",
      "status": "posted"
    }
  ]
}
```

## 2. Analizar los cargos con `detect_duplicates`

El [Host](../../mcp-host/src/mcp_host/features/duplicate_charge/review.py) pasa el objeto anterior como argumentos de la segunda llamada. El modelo no necesita reconstruir los movimientos. La función Python [find_duplicates](../../mcp-server/src/mcp_server/features/detect_duplicates/rules.py) compara los cargos contabilizados con una ventana de 60 segundos y devuelve este resultado.

```json
{
  "candidates": [
    {
      "pair": {"original_id": "MOV-1002", "disputed_id": "MOV-1007"},
      "seconds_apart": 8,
      "reasons": ["Misma tarjeta, comercio, importe y moneda", "Diferencia de 8 segundos"]
    }
  ]
}
```

El Host envía a `verify_payment` únicamente el par seleccionado para consultar la evidencia del procesador. Dos cargos similares pueden corresponder a compras distintas. El recorrido continúa con `summarize_case` y, si hay permiso y consentimiento, con `create_claim`.

## Desde una prueba independiente

Las [pruebas por MCP](../../tests/architecture/test_detection.py) publican únicamente `detect_duplicates` detrás del Gateway. El [registro de prueba](../../tests/architecture/detection_registry.py) fija la ventana en 60 segundos. El servidor aislado no incluye las demás herramientas ni los clientes del banco, del procesador o del modelo. Las [pruebas de la regla](../../mcp-server/tests/features/test_detect_duplicates.py) comprueban también los cambios de tarjeta, comercio, importe y moneda.

Desde la raíz, con las dependencias de desarrollo del servidor instaladas:

```sh
uv run --project mcp-server python -m pytest -c mcp-server/pyproject.toml tests/architecture/test_detection.py mcp-server/tests/features/test_detect_duplicates.py
```

| Prueba | Datos de entrada | Resultado esperado |
| --- | --- | --- |
| Repetición | Los dos movimientos del [ejemplo](../../contracts/fraud/examples.v1.json), ventana fija de 60 segundos | Siempre el mismo par, separado por 8 segundos |
| Límite inclusivo | Mismos cargos separados por 60 o 61 segundos | Un candidato a los 60 segundos y ninguno a los 61 |
| ID repetido | Dos copias de `MOV-1002` y una de `MOV-1007` | Un solo par, sin comparar el cargo consigo mismo |
| Lista vacía | `{"transactions": []}` | `{"candidates": []}` |
| Varios pares | Tres cargos a los 0, 8 y 68 segundos | Dos candidatos con sus motivos, sin veredicto |
| Cambio de regla | Ambos movimientos con una ventana de prueba de 7 segundos | Ningún candidato |

La duración de la ventana pertenece a la configuración del servidor. La consulta por fechas depende de los datos del banco y puede cambiar aunque se repitan las fechas. La detección sobre una lista fija se puede probar de manera aislada.

## Anotaciones MCP

La [especificación MCP 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/schema#toolannotations) incluye un título y cuatro indicadores de comportamiento. La tabla propone títulos y conserva los indicadores del contrato local. Un guion indica que el indicador solo tiene sentido para escrituras.

| Herramienta | `title` propuesto | `readOnlyHint` | `destructiveHint` | `idempotentHint` | `openWorldHint` |
| --- | --- | --- | --- | --- | --- |
| `get_transactions` | Consultar movimientos | true | — | — | false |
| `detect_duplicates` | Comparar cargos | true | — | — | false |
| `verify_payment` | Verificar el pago | true | — | — | true |
| `summarize_case` | Resumir el caso | true | — | — | false |
| `create_claim` | Registrar reclamo | false | false | true | false |

En el [contrato local](MCP-Server-Fraude.md), el procesador de pagos representa a un tercero. Al integrar el flujo completo, revisar `openWorldHint` también para `summarize_case`, que puede volver a consultar al procesador o usar Foundry externo.

La idempotencia se refiere a los efectos de repetir una operación. Registrar el mismo par de cargos para el mismo cliente conserva el identificador del reclamo. El determinismo se refiere al resultado de un cálculo con los mismos datos y reglas. Se demuestra con pruebas.

Para enseñar también una escritura destructiva y otra que puede producir efectos adicionales al repetirla, el [contrato inicial](../../contracts/fraud/tools.v1.json) ya contiene `reverse_transaction` y `notify_customer`. Estos ejemplos quedan fuera del recorrido del cliente.
