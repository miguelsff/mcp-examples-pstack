# Documentación de dominio

El proyecto usa un solo contexto. El host, el gateway, el servidor MCP y los servicios simulados comparten el vocabulario del caso de fraude.

## Antes de explorar el código

1. Lee `GLOSSARY.md` en la raíz para identificar los términos del dominio.
2. Consulta en `docs/adr/` las decisiones de arquitectura (ADR) que afecten al cambio.
3. Para el caso de cobro duplicado, consulta [la arquitectura de fraude](../fraud/Arquitectura-MCP-Fraude.md) y [el contrato de las herramientas](../../contracts/fraud/README.md).

Si aún no hay glosario o ADR, continúa con la documentación disponible. Crea el glosario al acordar el primer término y registra cada decisión de arquitectura cuando se tome.

## Al proponer cambios

Usa los términos del glosario en tickets, propuestas, código y pruebas. Si falta un concepto, comprueba si ya tiene otro nombre antes de proponer uno nuevo.

Si una propuesta contradice una decisión vigente, identifica el ADR por número y título, explica la discrepancia y justifica por qué convendría revisarlo.
