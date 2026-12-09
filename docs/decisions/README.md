# Registros de decisiones de arquitectura (ADR)

| ADR | Título | Estado |
|---|---|---|
| [ADR-001](ADR-001-modular-architecture.md) | Arquitectura modular y separación de responsabilidades | Aceptado |
| [ADR-002](ADR-002-python-engine.md) | Python como lenguaje del motor | Aceptado |
| [ADR-003](ADR-003-agent-adapters.md) | Arquitectura basada en adaptadores de agentes | Aceptado |
| [ADR-004](ADR-004-global-and-project-configuration.md) | Configuración global y específica por proyecto | Aceptado |
| [ADR-005](ADR-005-secure-by-default.md) | Seguridad, aprobación y aislamiento por defecto | Aceptado |
| [ADR-006](ADR-006-data-formats.md) | Formatos de datos | Aceptado |
| [ADR-007](ADR-007-jsonschema-dependency.md) | `jsonschema` como dependencia de ejecución | Aceptado |
| [ADR-008](ADR-008-contract-versioning.md) | Versionado de contratos | Aceptado; sustituido en parte por ADR-021 |
| [ADR-009](ADR-009-evidence-and-observability.md) | Evidencias y observabilidad | Aceptado |
| [ADR-010](ADR-010-policy-approvals-lifecycle.md) | Política, aprobaciones y ciclo de vida de las tareas | Aceptado |
| [ADR-011](ADR-011-external-process-executors.md) | Integración de ejecutores mediante procesos externos | Aceptado |
| [ADR-012](ADR-012-cursor-cli-version-compatibility.md) | Compatibilidad entre versiones de Cursor CLI | Aceptado |
| [ADR-013](ADR-013-process-timeouts-cancellation-limits.md) | Timeouts, cancelaciones y límites de salida | Aceptado |
| [ADR-014](ADR-014-cursor-permissions-and-isolation.md) | Permisos y aislamiento del ejecutor Cursor | Aceptado |
| [ADR-015](ADR-015-cursor-communication-format.md) | Formato de comunicación con Cursor | Aceptado |
| [ADR-016](ADR-016-provider-configuration.md) | Separación entre configuración del proveedor y configuración genérica | Aceptado |
| [ADR-017](ADR-017-claude-code-integration-mechanism.md) | Mecanismo de integración con Claude Code | Aceptado |
| [ADR-018](ADR-018-plans-limits-and-approval-requests.md) | Planes, límites de orquestación y solicitudes de aprobación | Aceptado |
| [ADR-019](ADR-019-reliable-orchestration-state.md) | Estado de orquestación fiable: intentos con registro previo, cerrojos del sistema y registros atómicos | Aceptado |
| [ADR-020](ADR-020-design-engineering-workflows.md) | Workflows de Design Engineering | Aceptado |
| [ADR-021](ADR-021-verification-by-comparison.md) | Verificación por comparación y versión menor por contrato | Aceptado |
| [ADR-022](ADR-022-resource-types-and-tool-catalog.md) | Tipos de recurso de Figma y catálogo de herramientas | Aceptado |

## Reglas

- Cada ADR contiene: Estado, Contexto, Decisión, Alternativas consideradas y Consecuencias.
- Los ADR aceptados no se reescriben. Un cambio de rumbo es un nuevo ADR que marca el anterior como `Sustituido por ADR-NNN`.
- Nombre de archivo: `ADR-NNN-titulo-corto-en-kebab-case.md`.
