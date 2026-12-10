# Registro de cambios

Todos los cambios relevantes de este proyecto se documentan aquí. El formato sigue
[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto adoptará
[Versionado Semántico](https://semver.org/lang/es/) a partir de su primera versión publicada.

## [Sin publicar]

### Añadido (fase 4 — workflows de Figma, simulados)

- ADR-020 (workflows), ADR-021 (verificación por comparación y versión menor por contrato; sustituye
  en parte a ADR-008) y ADR-022 (tipos de recurso de Figma y catálogo de herramientas).
- Versión menor por contrato: `task`, `adapter-response`, `evidence` y `project-config` admiten 1.1;
  los documentos 1.0 se siguen aceptando. Campos nuevos: `tools`, `expected` (solo `VERIFY`) y
  `workflow` en la tarea; `observed` en la respuesta del adaptador; `trace` (sin valores) en la
  evidencia; sección `[tools]` en la configuración del proyecto.
- El motor compara `expected` con `observed`: si no coinciden, el `VERIFY` queda en
  `REQUIRES_REVIEW` aunque el ejecutor afirme `verified: true`.
- Catálogo genérico de herramientas (`security/tools.py`) y catálogo `figma-mcp` 1.0: seis tipos de
  recurso (tres operativos), denegación por defecto, un proyecto solo puede restringirlo.
- Ejecutor simulado `figma-sim` (`adapters/figma/`) sobre un fixture JSON local; opción
  `--figma-fixture`.
- Workflows `figma-inspect`, `figma-update-text` y `figma-set-variable`; comandos `list-workflows` y
  `build-plan`. Las solicitudes de aprobación marcan los recursos compartidos (`shared_resources`).
- Proyectos de ejemplo `demo-figma` y `demo-figma-readonly`, fixture `examples/figma/`, skill
  actualizada (`references/workflows.md`) y pruebas de aceptación `test_phase4.py`.

### Cambiado (fase 4)

- Una tarea `"1.1"` ya no se rechaza con `UNSUPPORTED_CONTRACT_VERSION` (ADR-021).
- `core.config.load_config` y `merge` exigen `known_catalogs` de forma explícita (sin valor por
  defecto), para que ningún llamador omita sin querer la denegación de tipos de recurso de catálogo.
- El aviso `VERIFICATION_REQUIRED` por discrepancia solo se añade si el ejecutor afirma `verified: true`.

### Corregido (fase 4 — revisión previa al merge)

- `build-plan` admite `--input-json NOMBRE=JSON` para pasar números y booleanos: con `--input`, todo
  valor es texto y una variable numérica o booleana de `figma-set-variable` cambiaba de tipo sin que
  `VERIFY` lo detectara (aviso R3 de la revisión de la fase 4). Se rechazan `null`, listas, objetos y
  números no finitos.

### Documentación (cierre de fases, 2026-12-09)

- Fase 1 completada (GitHub Actions en verde en Python 3.11 y 3.12) y fase 3 cerrada técnicamente;
  su habilitación operativa sigue asignada a la fase 5. Comienza la fase 4.

### Añadido (fase 3 — integración con Claude Code)

- ADR-017 (skill de Claude Code + CLI; sin servidor MCP ni SDK de modelos) y ADR-018 (planes,
  límites de orquestación y solicitudes de aprobación).
- Contrato `plan` 1.0 (`schemas/plan.schema.json`): pasos secuenciales con tarea completa,
  dependencias hacia atrás, resultado esperado, criterios de éxito y `requires_approval`.
- Paquete genérico `orchestration`: validación de planes, límites (`orchestration.toml`), ejecución
  paso a paso a través del motor, registro de intentos de solo escritura, solicitudes y decisiones
  de aprobación, y clasificación `next_action`/`reason` de cada resultado.
- Comandos de CLI `capabilities`, `validate-plan`, `run-step`, `plan-status`, `request-approval`,
  `decide-approval` y `show-evidence`.
- Skill `skills/design-orchestrator/` (`/design-orchestrator <objetivo>`, invocación solo explícita)
  con referencias de contratos, comandos, planificación, seguridad, resultados y ejemplos.
  Instalación manual: `docs/orchestration/skill-installation.md`.
- Ejemplos sintéticos A–H (`examples/orchestration/`) y límites de ejemplo para `demo-docs`.
- Pruebas: unitarias (plan, límites, aprobaciones, paquete de la skill), integración
  (`test_plan_runner.py`) y aceptación (`test_phase3.py`). Solo simulaciones: ninguna prueba inicia
  sesiones de Claude o Cursor.

### Corregido (fase 3 — prueba manual del 2026-12-09)

- `decide-approval` indica en stderr la raíz de evidencias en la que buscó cuando no encuentra la
  solicitud. La salida JSON no cambia.
- El texto de confirmación de `decide-approval` decía «rejecte» al rechazar.
- Skill: `created_at` se toma de la hora actual (`date -u`) y Claude ya no dicta los caracteres de
  confirmación de la huella.

### Corregido (fase 3 — revisión de fiabilidad DEO-004-R, ADR-019)

- **Escrituras duplicadas:** el intento se registraba después del despacho y una caída entre ambos
  permitía reenviarlo. Ahora la intención (con su `run_id`) se persiste antes de llamar al motor; si
  no se puede, no se despacha nada (`record_failed`). Un intento sin resultado queda en
  `outcome_unknown`, nunca se repite y, si es una escritura, solo lo resuelve un `VERIFY` que la
  cubra o una persona.
- **Cerrojos huérfanos:** el cerrojo de archivo `O_EXCL` dejaba el plan en `plan_busy` tras una
  caída. Ahora es un `flock` que el sistema libera al morir el proceso.
- **Registros no atómicos:** un fallo a mitad de escritura dejaba un registro vacío o truncado.
  Ahora se escriben con temporal, `fsync` y `link`, y se validan al leerlos; uno inválido produce
  `state_corrupt` y nunca se ignora.
- **Errores sin JSON:** registros corruptos o ilegibles terminaban con error interno sin salida
  estructurada. Los siete comandos de orquestación responden con JSON (`state_corrupt`, exit 6;
  `state_unavailable`, exit 1).
- **Aprobaciones:** una decisión escrita a mano incoherente con su solicitud (autoaprobación, otra
  tarea, aprobador distinto, posterior a la caducidad) ya no se usa, y una solicitud pedida con
  otros límites que los del plan se rechaza (`limits_changed`).
- `plan-status` informa de `running`, `outcome_unknown` e `in_progress` por paso, y de
  `plan_changed`/`limits_changed` en lugar de tratar esos casos como corrupción.
- Revisión por bloques: un fallo del motor tras volver el adaptador ya no permite reenviar el paso;
  esperar una aprobación pendiente no consume `max_steps`; una solicitud pedida con otros límites se
  renueva; la pantalla de `decide-approval` escapa caracteres de control e invisibles; los nombres se
  validan y normalizan; las decisiones se comprueban también en su duración; registros con JSON
  patológico, campos incompletos, FIFO o archivos inesperados dan `state_corrupt`; cualquier fallo
  inesperado de un comando de orquestación responde con JSON (`internal_error`).
- Pruebas de regresión: `tests/integration/test_plan_reliability.py`,
  `tests/integration/test_orchestration_hardening.py` y
  `tests/integration/test_orchestration_cli_errors.py` (caídas simuladas, procesos locales que
  mantienen el cerrojo, registros truncados, fallos de disco y decisiones concurrentes).

### Documentación (fase 3)

- `docs/orchestration/` (flujo, configuración, aprobaciones, evidencias, qué es real o simulado);
  `docs/cli.md`, `README.md`, `ARCHITECTURE.md`, `ROADMAP.md` y `SECURITY.md` actualizados.
  `SECURITY.md` distingue los controles en código de las instrucciones de la skill y documenta que
  la aprobación local no es una frontera de seguridad.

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
