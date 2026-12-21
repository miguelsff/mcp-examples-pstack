# Clasificación de tareas locales

Escribe una sola línea `Status:` en la cabecera de cada ficha de implementación y una línea `Category:` con `bug` o `enhancement`.

| Valor de `Status` | Cuándo usarlo |
| --- | --- |
| `needs-triage` | Falta evaluar la solicitud. |
| `needs-info` | Falta información de quien hizo la solicitud. |
| `ready-for-agent` | El alcance y los criterios permiten implementarla de forma autónoma. |
| `ready-for-human` | La implementación requiere intervención humana. |
| `wontfix` | Se decidió descartar la solicitud. |

Al cambiar de estado, conserva la categoría, las dependencias y los comentarios. Si descartas la solicitud, registra el motivo y [cierra la ficha](issue-tracker.md#formato-de-una-ficha).
