# ADR-006: Formatos de datos

- **Estado:** Aceptado
- **Fecha:** 2026-12-03
- **Completa:** ADR-004 (formato de configuración pendiente)

## Contexto

El motor intercambia datos con personas (configuración), con el orquestador y los adaptadores
(tareas y resultados) y con herramientas de auditoría (evidencias y logs). Cada uso tiene
necesidades distintas: legibilidad, validación estricta o escritura incremental.

## Decisión

| Uso | Formato | Lectura / escritura |
|---|---|---|
| Configuración humana (global y por proyecto) | TOML | `tomllib` (biblioteca estándar, solo lectura) |
| Tareas, resultados, aprobaciones y evidencias | JSON | `json` (biblioteca estándar) |
| Contratos | JSON Schema, draft 2020-12 | `jsonschema` (ADR-007) |
| Logs estructurados | JSONL (un objeto JSON por línea) | `json` (biblioteca estándar) |

Los esquemas se distribuyen como datos del paquete (`design_orchestrator/schemas/*.schema.json`)
y se referencian entre sí mediante identificadores `urn:design-orchestrator:schema:<nombre>`,
resueltos desde un registro local, nunca por red.

## Alternativas consideradas

- **YAML para la configuración:** muy extendido, pero requiere una dependencia y tiene ambigüedades de tipos conocidas.
- **JSON para la configuración:** sin dependencias, pero sin comentarios y menos cómodo para personas.
- **Logs en texto plano:** fáciles de leer, pero difíciles de filtrar y auditar de forma fiable.

## Consecuencias

- Positivas: la configuración y los logs no requieren dependencias; los contratos son validables con un estándar.
- Negativas: el motor no escribe TOML (`tomllib` solo lee); generar configuraciones (fase 6) necesitará plantillas de texto.
