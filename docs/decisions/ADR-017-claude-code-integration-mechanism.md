# ADR-017: Mecanismo de integración con Claude Code

- **Estado:** Aceptado
- **Fecha:** 2026-12-04

## Contexto

En la fase 3, Claude Code actúa como orquestador: interpreta un objetivo humano, planifica,
genera tareas, delega en el motor, interpreta resultados y pide aprobaciones. El motor (fase 1) es
determinista y solo se expone con la CLI `design-orchestrator`. Hay que decidir cómo invoca Claude
al motor sin darle un camino para saltarse la política (ADR-005, ADR-010) y sin acoplar el núcleo
a Claude (ADR-003).

## Decisión

**Skill de Claude Code más la CLI existente.**

- La skill `design-orchestrator` vive en el repositorio (`skills/design-orchestrator/`) y se
  instala manualmente (`docs/orchestration/skill-installation.md`). Nada modifica `~/.claude`.
- Se invoca solo de forma explícita: `/design-orchestrator <objetivo>` (`disable-model-invocation:
  true`). El objetivo llega en `$ARGUMENTS`. No hay interceptación automática.
- La skill solo usa comandos `design-orchestrator`. No ejecuta Cursor CLI ni servidores MCP.
- La CLI gana comandos **genéricos**, útiles para cualquier orquestador (persona, script o agente):
  `capabilities`, `validate-plan`, `run-step`, `plan-status`, `request-approval`,
  `decide-approval` y `show-evidence` (ADR-018). Ninguno nombra a Claude; la lógica vive en el
  paquete `orchestration`, que no menciona agentes ni herramientas concretas.
- Sin servidor MCP propio y sin SDK de modelos: ninguna necesidad de esta fase los requiere.

## Alternativas consideradas

| Opción | A favor | En contra | Decisión |
|---|---|---|---|
| **Skill + CLI** | Sin dependencias nuevas; reutiliza contratos, JSON y códigos de salida; cualquier orquestador usa la misma interfaz; los permisos de Claude Code se aplican a cada comando. | La skill es texto: no obliga a nada; Claude puede ejecutar otros comandos con los mismos permisos. | Elegida. |
| **Servidor MCP propio** | Herramientas tipadas; menos texto que interpretar. | Nueva superficie de red/IPC y un proceso más; misma identidad de usuario, por lo que no añade separación de privilegios; dependencia nueva (ADR-002). | Aplazado; se reconsidera si varios clientes necesitan herramientas tipadas. |
| **SDK de modelos** | Bucle de agente controlado desde Python. | Introduce planificación autónoma con un modelo dentro del motor, contra ADR-001/ADR-002 y el límite de la fase; requiere credenciales. | Rechazado. |
| **Híbrido (skill + MCP)** | Combinaría ambos. | Suma los costes de ambos sin resolver la separación de privilegios. | Rechazado en esta fase. |

## Consecuencias

- Positivas: la integración es reproducible con simulaciones; el núcleo y los contratos no cambian;
  otro orquestador puede usar los mismos comandos.
- Negativas: el cumplimiento de la skill es conductual. Los controles efectivos son los del código
  (política, límites, aprobaciones vinculadas, registros de solo escritura). La separación de
  privilegios real queda para la fase 5.
- Integración real con Claude Code pendiente de una prueba manual: en esta fase solo se han
  ejecutado simulaciones.
