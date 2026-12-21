# Consulta de movimientos y detección de posibles duplicados

El cliente escribe «Me cobraron dos veces». El Host utiliza [dos herramientas independientes](../adr/0011-separar-consulta-y-deteccion.md). Los datos de este ejemplo proceden de los [casos de prueba del contrato](../../contracts/fraud/examples.v1.json).

## 1. Consultar los movimientos con `get_transactions`

El [escenario predeterminado](../../mocks/scenarios.yaml) llama a `get_transactions` con `{}`. En una prueba manual puedes enviar las dos fechas opcionales para limitar la consulta al día de la compra.

```json
{
  "date_from": "2025-10-11",
  "date_to": "2025-10-11"
}
```

El servidor consulta al banco simulado y devuelve los movimientos autorizados. El Host pasa la lista a la detección.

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

El Host envía a `verify_payment` únicamente el par seleccionado para consultar la evidencia del procesador. Dos cargos similares pueden corresponder a compras distintas. Tras `summarize_case`, el Host solo ofrece registrar un reclamo si el veredicto es `confirmed` y el cliente tiene permiso. Solo invoca `create_claim` si el cliente acepta la propuesta para ese par.

## Desde una prueba independiente

Las [pruebas por MCP](../../tests/fraud/test_detection.py) publican únicamente `detect_duplicates` detrás del Gateway. El [registro de prueba](../../tests/fraud/detection_registry.py) fija la ventana en 60 segundos. El servidor aislado no incluye las demás herramientas ni los clientes del banco, del procesador o del modelo. Las [pruebas de la regla](../../mcp-server/tests/features/test_detect_duplicates.py) comprueban también los cambios de tarjeta, comercio, importe y moneda.

Desde la raíz, con las dependencias de desarrollo del servidor instaladas:

```sh
uv run --offline --no-sync --project mcp-server python -m pytest -c mcp-server/pyproject.toml tests/fraud/test_detection.py mcp-server/tests/features/test_detect_duplicates.py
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

La [especificación MCP 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/schema#toolannotations) incluye un título y cuatro indicadores de comportamiento. La tabla muestra los títulos e indicadores del [contrato de la demo](../../contracts/fraud/tools.v1.json). Un guion indica que el indicador solo tiene sentido para escrituras.

| Herramienta | `title` | `readOnlyHint` | `destructiveHint` | `idempotentHint` | `openWorldHint` |
| --- | --- | --- | --- | --- | --- |
| `get_transactions` | Consultar movimientos | true | — | — | false |
| `detect_duplicates` | Comparar cargos | true | — | — | false |
| `verify_payment` | Verificar el pago | true | — | — | true |
| `summarize_case` | Resumir el caso | true | — | — | true |
| `create_claim` | Registrar reclamo | false | false | true | false |

El procesador de pagos representa a un tercero. Tanto `verify_payment` como `summarize_case` declaran `openWorldHint: true`: el resumen puede volver a consultar al procesador o usar un modelo externo.

La idempotencia se refiere a los efectos de repetir una operación. Registrar el mismo par de cargos para el mismo cliente conserva el identificador del reclamo. El determinismo se refiere al resultado de un cálculo con los mismos datos y reglas. Se demuestra con pruebas.
