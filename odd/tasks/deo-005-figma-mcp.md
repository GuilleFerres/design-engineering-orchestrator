# DEO-005 — Figma MCP Integration (fase 4)

Objetivo: primeros workflows de Design Engineering que leen, escriben y verifican Figma a través del ejecutor, cerrados técnicamente solo con simulaciones.
Rama: `feat/figma-mcp` (base 88cbc72, desde `main` 478947e). Entrega: sin commits salvo petición explícita (AGENTS.md prevalece sobre los commits por unidad de ODD); push, PR y merge los decide la persona. Pruebas: `pytest` (Python 3.11 y 3.12).

## Specs

- S1 (D1) "Contemplar desde el diseño de los contratos los seis tipos de recurso: archivo, nodo, variable, componente, estilo y página." "Limitar la implementación operativa de esta fase a archivo, nodo y variable. Los demás deben quedar previstos como extensiones futuras, sin simular capacidades que todavía no existen ni introducir abstracciones innecesarias."
- S2 (D2) Workflows "figma-inspect", "figma-update-text", "figma-set-variable". "Diferenciar explícitamente las operaciones de lectura, escritura localizada y escritura sobre recursos compartidos. Las operaciones de escritura deberán contemplar autorización, aprobación humana cuando corresponda, trazabilidad y verificación del resultado."
- S3 (D3) Modelo híbrido: "Catálogo central, versionado y revisado de herramientas conocidas por el orquestador." "Configuración específica de cada proyecto consumidor para restringir las herramientas permitidas." "Un proyecto consumidor nunca podrá ampliar unilateralmente las capacidades autorizables por el catálogo central." "Denegación por defecto de herramientas desconocidas o no autorizadas." "Separar la disponibilidad de una herramienta de la autorización efectiva para ejecutarla." "El orquestador debe seguir siendo genérico y reutilizable entre proyectos."
- S4 (D4) "No modificar Cursor CLI en esta fase ni adelantar su integración de escritura." "Mantener las restricciones del ADR-014. La integración real con Figma MCP deberá abordarse en la fase 5 junto con los mecanismos de aislamiento."
- S5 Directrices: "Claude razona y planifica; el motor valida y autoriza; el adaptador ejecuta." "Mantener la separación entre planificación, autorización y ejecución." "No ejecutar operaciones reales contra Figma en esta fase." "Utilizar fixtures y simulaciones para las pruebas." "No considerar las restricciones de un prompt como mecanismos efectivos de seguridad." "Actualizar los ADR y la documentación correspondientes." "Mantener la compatibilidad con las capacidades existentes." "No modificar main."
- S6 Criterios del ROADMAP: "Los workflows de lectura se ejecutan sin permiso de escritura." "Los workflows de escritura requieren aprobación y se verifican releyendo el resultado; no hay reintentos sin verificación." "Las operaciones destructivas en Figma se deniegan por defecto (probado)."
- S7 "Antes de implementar, revisa estas decisiones contra la arquitectura y los ADR existentes, identifica posibles incompatibilidades y define los criterios de aceptación de la fase. No amplíes su alcance innecesariamente."

### Criterios de aceptación (aprobados el 2026-12-09)

- A1 (S6) Un workflow de lectura se ejecuta con una política sin `WRITE`; ninguna tarea que genere pide herramientas de escritura.
- A2 (S6, S2) Un workflow de escritura queda `BLOCKED` hasta una decisión humana registrada, ejecuta la escritura una sola vez y no se da por terminado hasta un `VERIFY` que relee el recurso.
- A3 (S2, S5) Si lo observado al releer no coincide con lo esperado, el paso queda `REQUIRES_REVIEW` aunque el ejecutor afirme `verified: true`. Sin reintento.
- A4 (S6) `DESTRUCTIVE` sobre recursos de Figma se rechaza por defecto en plan, motor y catálogo (probado).
- A5 (S3) Una herramienta desconocida, no autorizada por el proyecto o de una clase superior a la operación de la tarea se deniega en código, antes de la ejecución simulada (probado).
- A6 (S3) Una configuración de proyecto que intente autorizar una herramienta ausente del catálogo, o con una clase mayor, se rechaza al validarla.
- A7 (S2) Las escrituras sobre recursos compartidos (`figma_variable`) exigen su propia regla de recurso en la política; una regla sobre nodos no las cubre, y la solicitud de aprobación indica que el recurso es compartido.
- A8 (S1) Componente, estilo y página están en el catálogo de tipos marcados como no operativos; una tarea que los use se rechaza con `UNSUPPORTED_RESOURCE_TYPE` o equivalente.
- A9 (S4) `CursorAdapter` y su configuración no cambian (diff vacío en `adapters/cursor/`).
- A10 (S5) La prueba de independencia del core sigue en verde; las 621 pruebas existentes siguen en verde y los contratos 1.0 siguen aceptándose.
- A11 (S2) Trazabilidad: la evidencia registra workflow y versión, herramientas efectivas, clase de impacto y resultado de la comparación, sin guardar valores (ADR-009).

## Tasks

| ID | Specs | Ruta | Estado |
|---|---|---|---|
| T0 | S7 | inline | hecho: revisión contra ADR y criterios A1–A11, aprobados |
| T1 | S1–S5 | inline | hecho: ADR-020, ADR-021, ADR-022; ADR-008 marcado como sustituido en parte |
| T2 | S3 | inline | hecho: `security/tools.py`, `[tools]` en `project-config` 1.1, política; `test_tool_catalog.py` |
| T3 | S2, S5 | inline | hecho: versión menor por contrato, `tools`/`expected`/`workflow`/`observed`/`trace`, comparación en el motor; `test_contracts_v11.py`, `test_engine_comparison.py` |
| T4 | S1, S5 | inline | hecho: catálogo `figma-mcp` 1.0 y `figma-sim` con fixtures; `test_figma_sim.py` |
| T5 | S2 | inline | hecho: tres workflows, `list-workflows`, `build-plan`, `--figma-fixture`, `shared_resources`; `test_workflows.py` |
| T6 | S2, S5 | inline | hecho: SKILL.md y `references/workflows.md`, `commands.md`, `contracts.md` |
| T7 | S6 | inline | hecho: `test_phase4.py` (A1–A8, A11), README, ROADMAP, ARCHITECTURE, CHANGELOG, docs |

## Log

- L1 (2026-12-09): borrador DEO-005 redactado por Claude a petición de la persona («redacta tú»); la persona responde con las decisiones D1–D4 y directrices citadas en S1–S7 (texto completo en la conversación).
- L2: revisión contra ADR (T0). Fricciones: (1) los contratos genéricos no pueden nombrar Figma (ADR-003), así que los seis tipos viven en un catálogo de `workflows/`/`adapters/`, no en `schemas/`; (2) no hay clase de operación para «escritura compartida» y añadirla rompe el enum del contrato: se expresa como atributo de impacto del catálogo más regla de recurso propia; (3) ADR-009 prohíbe guardar parámetros y datos del adaptador, así que lo esperado no puede ir en `parameters` si debe trazarse, y la evidencia guarda huellas y el resultado, no valores; (4) ADR-008 tiene un único `SUPPORTED_MINOR = 0` para todos los contratos: subir `task` y `adapter-response` a 1.1 exige versión menor por contrato; (5) con Cursor bloqueado (D4), la restricción de herramientas solo se demuestra en el ejecutor simulado; su eficacia real con Figma MCP queda pendiente de la fase 5.
- L3 (2026-12-09): la persona responde «apruebo, dale» a A1–A11 y a las cinco resoluciones de L2.
- L4 diseño: versión menor por contrato (`task`, `adapter-response`, `evidence`, `project-config` → 1.1; el resto 1.0). `task` 1.1: `tools`, `expected` (solo VERIFY), `workflow {id, version}`. `adapter-response` 1.1: `observed`. `evidence` 1.1: `trace` (workflow, catálogo, herramientas, impacto, comparación, huella de lo esperado). `project-config` 1.1: `[tools] catalog, allowed`. Catálogo genérico en `security/tools.py`; datos del catálogo y workflows en `workflows/` (paquete); ejecutor simulado `figma-sim` en `adapters/figma/`. Ruta inline para todas las tareas: dependen unas de otras (sin motivo de escritor paralelo).
- L5 (2026-12-09): T1–T7 implementadas inline (sin motivo de escritor paralelo; las tareas dependen entre sí). RED observado en contratos, catálogo, comparación y workflows; el adaptador simulado se escribió tras sus pruebas sin ejecutar el RED. `pytest`: 718 pasan; `git diff --check` limpio; `adapters/cursor/` sin cambios respecto a `main` (A9). Python 3.11 no disponible en local (lo cubre CI).
- L6 verificación independiente (Risk: item 2, política de autorización): A1–A11 PASS en 3.12. Hallazgos corregidos: (1) sin `[tools]` las reglas de herramientas no se aplicaban a tipos `figma_*` → el motor deniega tipos de cualquier catálogo conocido si el proyecto no configura ese catálogo; (2) cada recurso del catálogo debe estar cubierto por una herramienta nombrada; (3) `expected: {}` se rechaza (`minProperties: 1`). Recomprobación limitada a esos hallazgos con pruebas nuevas: 726 pasan.
- L7 commits (2026-12-09, a petición de la persona): T1 → a6c4644 (ADR); T2+T3 → ac4930c (motor; Risk: item 2, autorización; commit propio para la revisión nativa, 673 pruebas en aislamiento); T4+T5+T6 → 232b3ad (workflows, figma-sim, CLI, skill; 726 pruebas); T7 docs de estado → último commit. Los commits del motor y de workflows superan las ~400 líneas por las pruebas.
- L8 revisión nativa (2026-12-09, consentimiento de la persona: «Review this change»): tramo 88cbc72..ac4930c (ADR + motor), lentes risk y reliability, linaje review-274d91a53118ca1e: **aprobado y confirmado** (autoridad consumida). Límite revisado: ac4930c. Hallazgos no bloqueantes (trabajo posterior): R1-001/R3-known-catalogs-unwired (en ese tramo `known_catalogs` por defecto vacío; la CLI lo conecta en 232b3ad, pero `load_config` sigue abierto por defecto para otros llamadores); R1-002 (huella SHA-256 sin sal de `expected`, atacable por diccionario si se comparten evidencias); R3-mismatch-warning-scope (el aviso se añade en cualquier discrepancia, el ADR-021 dice solo con `verified: true`); R3-shared-resources-untested y R3-store-shared-resources-empty (cubiertos por `test_a7_*` en 232b3ad y por las pruebas existentes de solicitudes).
- L9 evaluación: 232b3ad (workflows) y 4b5c249 (docs): riesgo medio, `under_budget`, sin revisión automática; quedan pendientes tras el límite ac4930c. Push y PR los decide la persona.
- L10 (2026-12-09): hallazgos R1-001 y R3-mismatch-warning-scope corregidos en 2a32e9b (`load_config` y `merge` exigen `known_catalogs`; el aviso de discrepancia solo aparece con `verified: true`). R1-002 (huella sin sal) sigue abierto como trabajo posterior.
- L11 (2026-12-10): la persona aprueba («dale») hacer push de `feat/figma-mcp` y abrir la PR contra `main`.
- L12 (2026-12-10): revisión previa al merge. Python 3.11 resuelto (CI en 3.11 y 3.12; local 3.11.16 con `uv`: 728 pasan). La persona sigue la recomendación («sigue tu recomendación»): R1-002 y la relectura independiente de `observed` pasan a la fase 5 (SECURITY.md «Límites conocidos» y criterios de la fase 5 en ROADMAP.md); revisión nativa explícita del tramo `ac4930c..HEAD` con lentes risk y reliability.
