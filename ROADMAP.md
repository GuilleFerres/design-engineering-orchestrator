# Roadmap

Cada fase termina con una revisión. **Una fase solo comienza cuando se han cumplido y revisado los
criterios de aceptación de la anterior.** Fase actual: **fase 2** (en revisión; la fase 1 sigue
en revisión en la PR #2 y la fase 2 se ha desarrollado encima por instrucción expresa).

| Fase | Nombre | Depende de | Estado |
|---|---|---|---|
| 0 | Fundamentos del proyecto | — | Completada (PR #1) |
| 1 | Core y contratos | 0 | En revisión |
| 2 | Adaptador Cursor CLI | 1 | En revisión |
| 3 | Integración con Claude Code | 1, 2 | Planificada |
| 4 | Integración con Figma MCP | 2, 3 | Planificada |
| 5 | Seguridad, aislamiento y observabilidad | 1–4 | Planificada |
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
  - [ ] La integración continua ejecuta las pruebas en las versiones de Python soportadas (workflow creado; pendiente de su primera ejecución en GitHub).
  - [x] El enfoque de validación con JSON Schema se decide mediante un ADR (ADR-007).

## Fase 2 — Adaptador Cursor CLI

- **Objetivo:** ejecutar tareas del motor mediante Cursor CLI como primer ejecutor real.
- **Entregables:** adaptador de Cursor CLI que implemente la interfaz de la fase 1 (`READ` y
  `VERIFY`); `ProcessRunner` con tiempos límite, cancelación y salida acotada; análisis de la salida
  del ejecutor como dato no confiable; configuración del proveedor; diagnóstico `cursor-doctor`;
  pruebas con fixtures **sintéticos** y procesos locales; documentación del adaptador; ADR-011 a ADR-016.
- **Dependencias:** interfaz y contratos de la fase 1.
- **Límites:** sin escrituras en Figma; las pruebas nunca llaman a modelos de IA reales (solo
  fixtures sintéticos o simulaciones); **ejecución real bloqueada** hasta disponer de aislamiento (ADR-014).
- **Criterios de aceptación:**
  - [x] El adaptador supera las pruebas de contrato de adaptadores (protocolo, registro, capacidades, respuesta validada por el motor).
  - [x] La salida del ejecutor malformada, demasiado grande o con apariencia de instrucciones se rechaza o se pone en cuarentena (probado).
  - [x] Si falta Cursor CLI, falla de forma segura con un error claro (`[cursor.not_installed]`, probado). La falta de credenciales se clasifica (`[cursor.authentication_required]`) solo con fixtures sintéticos.
  - [x] El core no cambia, salvo para el registro del adaptador: `core/` no se modifica; único cambio de contrato, `AdapterError` admite `INVALID_RESULT` (ADR-014).
  - [ ] Forma real del JSON de salida verificada con una ejecución autorizada (pendiente; requiere inferencia).
  - [ ] Ejecución real habilitada (bloqueada a propósito hasta la fase 5).

## Fase 3 — Integración con Claude Code

- **Objetivo:** permitir que Claude Code actúe como orquestador a través de una interfaz estable del motor.
- **Entregables:** mecanismo de invocación decidido (CLI, servidor MCP o ambos, mediante ADR);
  instrucciones del orquestador (en `AGENTS.md` o en la documentación del proyecto); flujo de
  traspaso de aprobaciones a la persona; ejemplo de extremo a extremo con el adaptador simulado.
- **Dependencias:** fases 1 y 2.
- **Límites:** el orquestador no puede saltarse la política del motor; todavía sin escrituras en Figma.
- **Criterios de aceptación:**
  - [ ] Claude Code puede enviar una tarea, recibir un resultado y consultar la evidencia sin acceso directo al ejecutor.
  - [ ] Las operaciones que requieren aprobación quedan en pausa hasta que se registra una decisión humana.
  - [ ] Una prueba de aceptación cubre el flujo con simulaciones.

## Fase 4 — Integración con Figma MCP

- **Objetivo:** primeros workflows de Design Engineering que leen, escriben y verifican Figma mediante el ejecutor.
- **Entregables:** definiciones de workflows (leer → planificar → escribir → verificar); paso de
  verificación que relee los efectos antes de informar del éxito; correspondencia de permisos por
  operación; pruebas basadas en fixtures.
- **Dependencias:** fases 2 y 3.
- **Límites:** las pruebas nunca acceden a archivos reales de Figma; el uso con archivos reales solo
  se produce en proyectos consumidores, con configuración y aprobación explícitas.
- **Criterios de aceptación:**
  - [ ] Los workflows de lectura se ejecutan sin permiso de escritura.
  - [ ] Los workflows de escritura requieren aprobación y se verifican releyendo el resultado; no hay reintentos sin verificación.
  - [ ] Las operaciones destructivas en Figma se deniegan por defecto (probado).

## Fase 5 — Seguridad, aislamiento y observabilidad

- **Objetivo:** reforzar el motor para su uso real.
- **Entregables:** modelo de amenazas; mecanismo de aislamiento de ejecutores (ADR); gestión de
  credenciales solo mediante variables de entorno o almacenes de secretos; ocultación completa de
  secretos; política de retención de evidencias; log de auditoría; separación de datos personales y
  corporativos en la configuración y las evidencias.
- **Dependencias:** fases 1 a 4.
- **Límites:** sin nuevas funcionalidades de producto.
- **Criterios de aceptación:**
  - [ ] Modelo de amenazas revisado; cada amenaza se asocia a un control o a un riesgo aceptado.
  - [ ] Las pruebas de fuga de secretos cubren logs, evidencias y mensajes de error.
  - [ ] Los ejecutores se ejecutan con el mínimo privilegio en el mecanismo de aislamiento elegido.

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
