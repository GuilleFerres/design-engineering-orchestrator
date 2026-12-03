# Registro de cambios

Todos los cambios relevantes de este proyecto se documentan aquí. El formato sigue
[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto adoptará
[Versionado Semántico](https://semver.org/lang/es/) a partir de su primera versión publicada.

## [Sin publicar]

### Añadido (fase 1 — core y contratos)

- Contratos versión 1.0 con JSON Schema y modelos tipados: Task, TaskResult, ProjectConfig,
  GlobalConfig, ExecutionContext, Approval, Evidence, ErrorDetail, AgentCapabilities y AdapterResponse.
- Códigos de error normalizados y rechazo explícito de versiones de contrato no soportadas.
- Máquina de estados de las tareas con transiciones ilegales bloqueadas; las escrituras no pueden
  terminar en `COMPLETED` sin verificación.
- Cargador de configuración TOML global y por proyecto, con precedencia documentada y rechazo de
  la ampliación silenciosa de permisos.
- `PolicyEngine` de denegación por defecto y aprobaciones simuladas vinculadas a la huella de la tarea.
- Interfaz `AgentAdapter`, `AdapterRegistry` y `MockAdapter` determinista.
- Motor de ejecución con evidencias JSON por ejecución y logs JSONL, con minimización de datos,
  ocultación de secretos y protección frente a la manipulación de rutas.
- CLI `design-orchestrator`: `validate-task`, `validate-config` y `run`.
- Integración continua en GitHub Actions con Python 3.11 y 3.12.
- ADR-006 a ADR-010, documentación de contratos, configuración y CLI, y ejemplos sintéticos.

### Cambiado

- `jsonschema` pasa a ser la única dependencia de ejecución (ADR-007); la prueba de dependencias
  de la fase 0 se ha adaptado en consecuencia.

### Añadido (fase 0 — fundamentos)

- Fundamentos de la fase 0: paquete `design_orchestrator` con estructura `src` y límites por
  responsabilidad (`core`, `adapters`, `contracts`, `workflows`, `security`, `skills`, `schemas`, `templates`).
- Documentación del proyecto en castellano: README, PRODUCT, ARCHITECTURE, ROADMAP, AGENTS, CLAUDE y SECURITY.
- Registros de decisiones de arquitectura ADR-001 a ADR-005.
- `pyproject.toml` (sin dependencias de ejecución; `pytest` como única dependencia de desarrollo),
  configuración de pytest, `.gitignore` y pruebas básicas de importación del paquete.
