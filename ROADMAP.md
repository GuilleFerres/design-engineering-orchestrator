# Roadmap

Cada fase termina con una revisión. **Una fase solo comienza cuando se han cumplido y revisado los
criterios de cierre técnico de la anterior.** Fase actual: **fase 4, en desarrollo**. Las fases 1 a 3
están cerradas técnicamente y revisadas (2026-12-09); su habilitación operativa pendiente está
asignada a la fase 5.

## Cierre técnico y habilitación operativa

Algunos criterios de una fase solo pueden cumplirse con capacidades de una fase posterior: el
adaptador de Cursor CLI (fase 2) no puede ejecutarse de verdad sin el aislamiento de la fase 5, y la
fase 5 depende de las fases 1 a 4. Para evitar esa dependencia circular, cada fase distingue:

| Concepto | Significado | Cómo se demuestra |
|---|---|---|
| **Cierre técnico** | La funcionalidad existe, cumple sus contratos y es segura por defecto | Pruebas automatizadas, simulaciones y procesos locales controlados |
| **Habilitación operativa** | La funcionalidad se usa con ejecutores, cuentas o datos reales | Aislamiento efectivo, comprobaciones controladas y **aprobación humana previa** |

Los criterios de habilitación operativa que se trasladan a otra fase **no se dan por cumplidos**: se
mantienen como pendientes en la fase de origen y se asignan explícitamente a la fase que los resuelve.

- Fase 2: validada técnicamente mediante simulaciones; su habilitación operativa pasa a la fase 5.
- Fases 3 y 4: pueden desarrollarse y cerrarse técnicamente mediante simulaciones.
- Fase 5: aislamiento efectivo, comprobación controlada del JSON real de Cursor y habilitación
  operativa, siempre con aprobación humana previa.

| Fase | Nombre | Depende de | Estado |
|---|---|---|---|
| 0 | Fundamentos del proyecto | — | Completada (PR #1) |
| 1 | Core y contratos | 0 | Completada (PR #2; GitHub Actions en verde) |
| 2 | Adaptador Cursor CLI | 1 | Cerrada técnicamente (simulaciones); habilitación operativa pendiente (fase 5) |
| 3 | Integración con Claude Code | 1, 2 | Cerrada técnicamente (PR #3; prueba manual con Claude Code el 2026-12-09); separación de privilegios pendiente (fase 5) |
| 4 | Integración con Figma MCP | 2, 3 | En desarrollo (simulaciones) |
| 5 | Seguridad, aislamiento y observabilidad | 1–4 | Planificada (incluye la habilitación operativa de Cursor CLI) |
| 6 | Configuración multiproyecto e instalación | 1, 5 | Planificada |
| 7 | Integración con Design Engineering Skills | 3, 6 | Planificada |
| 8 | Distribución y estabilidad | 1–7 | Planificada |

---

## Fase 0 — Fundamentos del proyecto

- **Objetivo:** una base limpia, documentada e importable que fije la arquitectura y los principios.
- **Entregables:** paquete con estructura `src`; estructura de directorios; README, PRODUCT,
  ARCHITECTURE, ROADMAP, AGENTS, CLAUDE, SECURITY y CHANGELOG; ADR-001 a ADR-005; `pyproject.toml`;
  `.gitignore`; configuración de pytest; pruebas básicas de importación.
- **Dependencias:** ninguna.
- **Límites:** sin lógica del motor, sin adaptadores, sin workflows, sin llamadas externas y sin commits por parte de los agentes.
- **Criterios de aceptación:**
  - [x] El paquete se instala en modo editable y se importa (verificado con Python 3.12; Python 3.11 se cubre en la CI de la fase 1).
  - [x] `pytest` pasa; `git diff --check` no muestra errores.
  - [x] La documentación indica claramente qué existe y qué está planificado; documentación, arquitectura y roadmap son coherentes.
  - [x] Cinco ADR con contexto, decisión, alternativas y consecuencias.
  - [x] Sin credenciales, datos de consumidores ni referencias específicas de ninguna organización en el repositorio.

## Fase 1 — Core y contratos

- **Objetivo:** un motor determinista que acepte, autorice, despache y registre tareas mediante
  contratos JSON validados, usando un ejecutor simulado.
- **Entregables:** JSON Schemas y modelos tipados (Task, TaskResult, ProjectConfig, ExecutionContext,
  Approval, Evidence, ErrorDetail, AgentCapabilities, AdapterResponse); versionado de contratos;
  máquina de estados; cargador de configuración TOML global y por proyecto; `PolicyEngine`;
  aprobaciones simuladas; interfaz `AgentAdapter`, `AdapterRegistry` y `MockAdapter`; motor de
  ejecución; evidencias JSON y logs JSONL; CLI `design-orchestrator`; integración continua en
  GitHub Actions; ADR-006 a ADR-010.
- **Dependencias:** fase 0.
- **Límites:** sin ejecutor real, sin MCP y sin red; sin persistencia ni reanudación de tareas;
  aprobaciones simuladas, no seguras.
- **Criterios de aceptación:**
  - [x] Los contratos no válidos se rechazan con errores accionables (probado).
  - [x] Las escrituras y operaciones destructivas se deniegan salvo que la política las permita y haya una aprobación registrada (probado).
  - [x] Cada tarea produce un registro de evidencia; los secretos nunca aparecen en los logs (probado).
  - [x] El core no importa ningún adaptador concreto ni hace referencia a ningún agente o herramienta específicos (probado).
  - [x] La integración continua ejecuta las pruebas en las versiones de Python soportadas (Python 3.11 y 3.12 en GitHub Actions, en verde desde la PR #2).
  - [x] El enfoque de validación con JSON Schema se decide mediante un ADR (ADR-007).

## Fase 2 — Adaptador Cursor CLI

- **Objetivo:** integrar Cursor CLI como primer ejecutor externo, validado técnicamente mediante
  simulaciones; su uso real queda para la habilitación operativa de la fase 5.
- **Entregables:** adaptador de Cursor CLI que implemente la interfaz de la fase 1 (`READ` y
  `VERIFY`); `ProcessRunner` con tiempos límite, cancelación y salida acotada; análisis de la salida
  del ejecutor como dato no confiable; configuración del proveedor; diagnóstico `cursor-doctor`;
  pruebas con fixtures **sintéticos** y procesos locales; documentación del adaptador; ADR-011 a ADR-016.
- **Dependencias:** interfaz y contratos de la fase 1.
- **Límites:** sin escrituras en Figma; las pruebas nunca llaman a modelos de IA reales (solo
  fixtures sintéticos o simulaciones); **ejecución real bloqueada** hasta disponer de aislamiento (ADR-014).
- **Estado:** cerrada técnicamente. Evidencias: 426 pruebas superadas (16 de regresión añadidas en la revisión DEO-003-R, tras reproducir y corregir cinco defectos); `cursor-doctor` contra Cursor CLI 2026.12.02-8b70b6c con `ok=true` (solo `--version` y `--help`); autenticación no comprobada; sin inferencia real; ejecución real bloqueada.
- **Criterios de cierre técnico:**
  - [x] El adaptador supera las pruebas de contrato de adaptadores (protocolo, registro, capacidades, respuesta validada por el motor).
  - [x] La salida del ejecutor malformada, demasiado grande o con apariencia de instrucciones se rechaza o se pone en cuarentena (probado).
  - [x] Si falta Cursor CLI, falla de forma segura con un error claro (`[cursor.not_installed]`, probado).
  - [x] El core no cambia, salvo para el registro del adaptador: `core/` no se modifica; único cambio de contrato, `AdapterError` admite `INVALID_RESULT` (ADR-014).
  - [x] La ejecución real permanece bloqueada y ninguna tarea, opción de CLI ni configuración puede activarla (probado).
- **Criterios de habilitación operativa (pendientes; se resuelven en la fase 5):**
  - [ ] Forma real del JSON de `--print --output-format json` verificada en una ejecución controlada y aprobada.
  - [ ] Falta de credenciales comprobada con un error real (hoy solo se clasifica con fixtures sintéticos).
  - [ ] Comportamiento real de `--mode ask`/`plan`, `--sandbox enabled` y de los servidores MCP configurados verificado (hoy solo consta en `--help`).
  - [ ] Autenticación comprobada sin exponer datos de la cuenta.
  - [ ] Ejecución real habilitada mediante un ADR que sustituya la decisión 1 de ADR-014.

## Fase 3 — Integración con Claude Code

- **Objetivo:** permitir que Claude Code actúe como orquestador a través de una interfaz estable del motor.
- **Entregables:** mecanismo de invocación decidido (CLI, servidor MCP o ambos, mediante ADR);
  instrucciones del orquestador (en `AGENTS.md` o en la documentación del proyecto); flujo de
  traspaso de aprobaciones a la persona; ejemplo de extremo a extremo con el adaptador simulado.
- **Dependencias:** fases 1 y 2.
- **Límites:** el orquestador no puede saltarse la política del motor; todavía sin escrituras en Figma.
  Se desarrolla y se cierra técnicamente con simulaciones (`MockAdapter` y `CursorAdapter` con
  fixtures); no requiere la ejecución real de Cursor CLI.
- **Entregado (DEO-004):** ADR-017 (skill + CLI; sin servidor MCP ni SDK) y ADR-018 (planes, límites
  y solicitudes de aprobación); skill `skills/design-orchestrator/` con instalación manual; comandos
  genéricos `capabilities`, `validate-plan`, `run-step`, `plan-status`, `request-approval`,
  `decide-approval` y `show-evidence`; ejemplos sintéticos A–H en `examples/orchestration/`.
- **Revisión de fiabilidad (DEO-004-R):** ADR-019. Corregido: intención registrada antes del
  despacho (sin reenvíos tras una caída; `outcome_unknown` recuperable solo por `VERIFY` o por una
  persona), cerrojo `flock` (sin cerrojos huérfanos), registros atómicos y validados
  (`state_corrupt`), errores JSON normalizados en los siete comandos, decisiones incoherentes con su
  solicitud rechazadas y solicitudes ligadas a sus límites. Guía de prueba manual reescrita.
- **Criterios de cierre técnico:**
  - [x] Un orquestador puede enviar una tarea, recibir un resultado y consultar la evidencia sin acceso directo al ejecutor (comprobado con la CLI y simulaciones).
  - [x] Las operaciones que requieren aprobación quedan en pausa (`BLOCKED` sin ejecutar) hasta que se registra una decisión humana; después, el mismo paso se recupera.
  - [x] Una prueba de aceptación cubre el flujo con simulaciones (`tests/acceptance/test_phase3.py`, ejemplos A–H).
  - [x] Prueba manual de la skill en una sesión real de Claude Code, con `MockAdapter` (2026-12-09; `docs/orchestration/skill-installation.md`).
- **Pendiente (no se da por cumplido):**
  - [ ] Aprobación con identidad y separación de privilegios efectiva: el orquestador puede hoy llegar a los mismos archivos y comandos que la persona (fase 5).
  - [ ] Escrituras reales: bloqueadas hasta la separación de privilegios (fase 5).
  - [ ] Resolución de intentos de resultado desconocido sin intervención humana (ejecutores
    idempotentes o con consulta de estado; fase 5). Hoy solo se garantiza como máximo un despacho
    por paso.

## Fase 4 — Integración con Figma MCP

- **Objetivo:** primeros workflows de Design Engineering que leen, escriben y verifican Figma mediante el ejecutor.
- **Entregables:** definiciones de workflows (leer → planificar → escribir → verificar); paso de
  verificación que relee los efectos antes de informar del éxito; correspondencia de permisos por
  operación; pruebas basadas en fixtures.
- **Dependencias:** fases 2 y 3.
- **Límites:** las pruebas nunca acceden a archivos reales de Figma; el uso con archivos reales solo
  se produce en proyectos consumidores, con configuración y aprobación explícitas. El cierre técnico
  se hace con simulaciones; el uso real depende de la habilitación operativa de la fase 5.
- **Criterios de aceptación:**
  - [x] Los workflows de lectura se ejecutan sin permiso de escritura (simulado; `tests/acceptance/test_phase4.py`).
  - [x] Los workflows de escritura requieren aprobación y se verifican releyendo el resultado; no hay reintentos sin verificación (simulado; ADR-021).
  - [x] Las operaciones destructivas en Figma se deniegan por defecto (probado en plan, motor y catálogo).
- **Estado (2026-12-09):** criterios cumplidos con simulaciones (ADR-020 a ADR-022), pendiente de la
  revisión de la persona. La integración real con Figma MCP queda para la fase 5, con el aislamiento.

## Fase 5 — Seguridad, aislamiento y observabilidad

- **Objetivo:** reforzar el motor para su uso real.
- **Entregables:** modelo de amenazas; mecanismo de aislamiento de ejecutores (ADR); gestión de
  credenciales solo mediante variables de entorno o almacenes de secretos; ocultación completa de
  secretos; política de retención de evidencias; log de auditoría; separación de datos personales y
  corporativos en la configuración y las evidencias; **habilitación operativa de Cursor CLI** (los
  criterios pendientes de la fase 2), previa aprobación humana.
- **Dependencias:** fases 1 a 4.
- **Límites:** sin nuevas funcionalidades de producto.
- **Criterios de aceptación:**
  - [ ] Modelo de amenazas revisado; cada amenaza se asocia a un control o a un riesgo aceptado.
  - [ ] Las pruebas de fuga de secretos cubren logs, evidencias y mensajes de error.
  - [ ] Los ejecutores se ejecutan con el mínimo privilegio en el mecanismo de aislamiento elegido.
  - [ ] El JSON real de Cursor CLI se comprueba en una ejecución controlada, dentro del aislamiento y con aprobación humana previa; parser y fixtures se actualizan con capturas reales marcadas como tales.
  - [ ] Los criterios de habilitación operativa de la fase 2 se cumplen y la ejecución real se habilita mediante un ADR, con aprobación humana.
  - [ ] La huella de `expected` en las evidencias usa HMAC con una clave local que no viaja con la evidencia (hallazgo R1-002 de la fase 4).
  - [ ] La relectura de `VERIFY` sobre Figma la hace un lector independiente del ejecutor, con sus propias credenciales de solo lectura.

## Fase 6 — Configuración multiproyecto e instalación

- **Objetivo:** adoptar el orquestador en cualquier repositorio sin bifurcarlo.
- **Entregables:** valores globales por defecto + configuración por proyecto con precedencia
  documentada (ADR-004); comando `init` que genere la configuración de un proyecto a partir de
  `templates/`; validación de la configuración; guía de instalación.
- **Dependencias:** fases 1 y 5.
- **Límites:** no se almacenan datos de consumidores en este repositorio.
- **Criterios de aceptación:**
  - [ ] Dos proyectos de ejemplo sintéticos funcionan con configuraciones distintas y el mismo motor.
  - [ ] La configuración de un proyecto solo puede restringir los valores de seguridad globales, nunca ampliarlos, salvo aprobación explícita.

## Fase 7 — Integración con Design Engineering Skills

- **Objetivo:** permitir que los workflows y el orquestador usen skills mantenidas de forma independiente.
- **Entregables:** mecanismo de descubrimiento y referencia de skills; correspondencia entre
  workflows y skills; reglas de versionado y compatibilidad.
- **Dependencias:** fases 3 y 6.
- **Límites:** las skills siguen siendo externas; el motor nunca las incrusta ni las modifica.
- **Criterios de aceptación:**
  - [ ] Un workflow referencia una skill por identificador y versión; si falta, falla con un error claro.
  - [ ] Las skills no pueden conceder permisos más allá de la política del proyecto.

## Fase 8 — Distribución y estabilidad

- **Objetivo:** una versión versionada, instalable y con soporte.
- **Entregables:** licencia; canal de distribución; versionado semántico y política de
  compatibilidad de contratos; automatización de publicaciones; guía de actualización; interfaces
  públicas estables documentadas.
- **Dependencias:** fases 1 a 7.
- **Límites:** sin cambios incompatibles en los contratos sin una versión mayor.
- **Criterios de aceptación:**
  - [ ] Instalación limpia desde el canal elegido en las versiones de Python soportadas.
  - [ ] Proceso de publicación documentado y reproducible.
  - [ ] Interfaces públicas y contratos de la versión 1.0 congelados y documentados.
