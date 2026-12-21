# Seguimiento local en Markdown

Para un cambio que se puede terminar en una sesión, acuerda el comportamiento, implementa con pruebas y revisa el resultado. No hace falta crear una ficha.

Para trabajos de varias sesiones, usa una carpeta por funcionalidad en `.scratch/<funcionalidad>/`. Esta carpeta queda fuera del control de versiones. Las decisiones duraderas pertenecen a los [documentos de dominio](domain.md), no solo a las fichas.

## Especificaciones y tareas

- `/to-spec`: guarda el alcance, los criterios de aceptación y las pruebas acordadas en `spec.md`.
- `/to-tickets`: presenta el desglose para aprobación. Guarda una tarea verificable por archivo en `issues/<NN>-<tarea>.md`. Numera desde `01`, primero las dependencias. Conserva los números existentes.
- `/implement` y `/implement-spec`: lee la especificación y las fichas locales. Elige una tarea abierta y sin bloqueos. Registra el resultado de las pruebas en su ficha.
- `/code-review`: contrasta los cambios con la especificación local o con lo acordado en la conversación, además de las reglas del proyecto.

En estas instrucciones, «publicar» significa guardar un archivo local y «consultar» significa leerlo. Para buscar por número, usa la carpeta de la funcionalidad activa. Si hay más de una coincidencia, pide la ruta. No envíes ni sincronices información sin una petición explícita del usuario.

## Formato de una ficha

```markdown
# 02 · Verificar el resultado

Status: ready-for-agent
Category: enhancement
Blocked by: 01

## Resultado esperado

El usuario puede comprobar el resultado de la operación.

## Criterios de aceptación

- [ ] La prueba reproduce el comportamiento acordado.

## Comments
```

Para listar las tareas abiertas, recorre `issues/` por número y excluye las que tengan `Closed:`. Usa un [estado de clasificación](triage-labels.md) y escribe `Blocked by: none` si no hay dependencias. Una tarea se desbloquea cuando todas sus dependencias están cerradas con el resultado requerido.

Añade los comentarios al final, sin sustituir el historial. Al cerrar, registra el motivo, las pruebas y el resultado en `## Comments` y añade `Closed: AAAA-MM-DD` en la cabecera.

## Wayfinder

Si hay decisiones pendientes antes de definir el alcance, guarda el mapa en `map.md` y una pregunta por archivo en `issues/`. Para estas preguntas usa `Type: research`, `prototype`, `grilling` o `task` y un estado de trabajo independiente del triage.

Elige la primera pregunta abierta por número cuyas dependencias estén resueltas. Marca `Status: claimed` antes de empezar. Al terminar, añade la respuesta en `## Answer`, marca `Status: resolved` y enlázala con una ruta relativa desde `## Decisions so far` del mapa.
