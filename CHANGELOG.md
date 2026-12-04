# Registro de cambios

Todos los cambios relevantes de este proyecto se documentan aquí. El formato sigue
[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto adoptará
[Versionado Semántico](https://semver.org/lang/es/) a partir de su primera versión publicada.

## [Sin publicar]

### Añadido (fase 2 — adaptador Cursor CLI)

- `ProcessRunner` y `SubprocessRunner` (`adapters/process.py`): listas de argumentos sin shell,
  validación de ejecutable y directorio, entorno explícito, lectura concurrente acotada, timeout,
  cancelación y terminación del grupo de procesos en POSIX; sin reintentos.
- `CursorAdapter` (`adapters/cursor/`) para `READ` y `VERIFY`: configuración del proveedor en
  `cursor.toml`, constructor de instrucciones, `CursorOutputParser` por capas con cuarentena de
  contenido con apariencia de instrucciones y normalización de errores (incluido el límite de uso).
- `BlockedProcessRunner`: la ejecución real de Cursor CLI queda bloqueada en esta fase.
- CLI: `run --adapter-config` (registra el adaptador `cursor` con la ejecución bloqueada) y
  `cursor-doctor` (solo `--version` y `--help`; sin inferencia ni autenticación).
- Fixtures sintéticos de Cursor CLI, ejemplo `examples/projects/demo-cursor/` y pruebas unitarias,
  de integración y de aceptación; salvaguarda en `conftest.py` que impide a las pruebas lanzar
  ejecutables reales.
- ADR-011 a ADR-016 y documentación de adaptadores (`docs/adapters/`).

### Documentación (cierre técnico DEO-003-C)

- ROADMAP distingue entre **cierre técnico** (simulaciones) y **habilitación operativa** (uso real
  con aislamiento y aprobación humana), y resuelve la dependencia circular entre las fases 2 y 5: la
  fase 2 queda cerrada técnicamente y su habilitación operativa pasa a la fase 5, con todos los
  criterios pendientes explícitos. Las fases 3 y 4 pueden desarrollarse con simulaciones.
- La fase 1 se mantiene en revisión hasta confirmar la primera ejecución de GitHub Actions.
- Evidencias de cierre registradas: 426 pruebas, 16 de regresión, cinco defectos corregidos,
  `cursor-doctor` con `ok=true` sobre la versión 2026.12.02-8b70b6c, autenticación no comprobada y
  sin inferencia real.
- Eliminadas de la documentación las rutas de instalación locales.

### Corregido (revisión DEO-003-R)

- La clasificación de errores ya no confunde números sueltos (`line 429`, `401 bytes`) ni nombres de
  archivo (`model.json not found`) con límites de uso, autenticación, permisos o modelos.
- `SubprocessRunner` no inicia el proceso si la cancelación ya se había solicitado.
- El parser rechaza también los resultados con stderr truncado.
- Una tarea cuyo contenido excede el tamaño máximo de instrucciones falla con
  `[cursor.prompt_too_large]` (antes, `INVALID_RESULT` con un mensaje engañoso).
- `cursor-doctor` busca `json`, `ask`/`plan` y `enabled` dentro de la entrada de cada opción, no en
  cualquier parte de la ayuda, y añade la comprobación `sandbox_option`.
- Documentadas las limitaciones de seguridad comprobadas en la revisión (SECURITY.md).

### Cambiado (fase 2)

- `AdapterError` admite también `INVALID_RESULT` (ADR-014). El esquema `AdapterResponse` no cambia.
- La prueba de independencia permite `subprocess` solo en `adapters/process.py` y comprueba que no
  se usa `shell=True` (ADR-011).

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
