# Arquitectura

> **Estado:** la fase 1 implementa el core, los contratos, la configuración, la política y las
> evidencias. La fase 2 añade `ProcessRunner` y el adaptador de Cursor CLI, **cerrado
> técnicamente** con simulaciones y con su **ejecución real bloqueada**; su habilitación operativa
> (aislamiento, JSON real verificado y aprobación humana) corresponde a la fase 5. Las aprobaciones
> son simuladas. Cada componente indica
> si está implementado, simulado o planificado.

## Resumen

Tres roles estrictamente separados:

1. **Orquestador (Claude Code):** razona, planifica, decide, delega y supervisa. Nunca accede
   directamente a los ejecutores ni a las herramientas externas; se comunica con el motor.
2. **Motor (Python):** determinista. Valida contratos, aplica permisos y aprobaciones, despacha
   tareas a los adaptadores, valida resultados y registra evidencias. No usa modelos de IA, no
   toma decisiones de diseño, no reintenta y no ejecuta tareas en paralelo.
3. **Ejecutores (mediante adaptadores):** realizan el trabajo (el primero: Cursor CLI con Figma MCP).
   Su salida es un dato no confiable hasta que el motor la valida.

```mermaid
flowchart LR
    O[Claude Code<br/>orquestador] -- Task JSON --> E
    subgraph E[Motor Python]
      C[contracts<br/>JSON Schema] --> K[core.engine<br/>ciclo de vida]
      CFG[core.config<br/>TOML] --> K
      K --> S[security<br/>PolicyEngine + aprobaciones]
      K --> R[adapters.registry]
      K --> V[validación del resultado]
      K --> L[core.evidence<br/>JSON + JSONL]
    end
    R --> A[AgentAdapter]
    A -. fase 1 .-> M[MockAdapter<br/>simulado]
    A --> CA[CursorAdapter<br/>fase 2]
    CA --> PR[ProcessRunner]
    PR -. bloqueado .-> X[Cursor CLI]
    X -. fase 4 .-> F[(Figma MCP)]
    E -- TaskResult JSON --> O
    AP[ApprovalProvider<br/>simulado] --> S
```

## Responsabilidades

| Responsabilidad | Ubicación | Estado |
|---|---|---|
| Orquestación y razonamiento | Claude Code (fuera del motor) | Planificado (fase 3) |
| Motor de ejecución | `core/engine.py` | ✅ Implementado |
| Ciclo de vida de las tareas | `core/lifecycle.py` | ✅ Implementado (en memoria) |
| Contratos | `contracts/`, `schemas/` | ✅ Implementado (versión 1.0) |
| Configuración global y por proyecto | `core/config.py` | ✅ Implementado (sin `init`, fase 6) |
| Política de autorización | `security/policy.py` | ✅ Implementado |
| Aprobaciones | `security/approvals.py` | 🧪 Simulado (`InMemoryApprovalProvider`) |
| Ocultación de secretos | `security/redaction.py` | ✅ Implementado (defensa adicional) |
| Interfaz y registro de adaptadores | `adapters/base.py`, `adapters/registry.py` | ✅ Implementado |
| Agentes ejecutores | `adapters/mock.py`, `adapters/cursor/` | 🧪 `MockAdapter` simulado; `CursorAdapter` validado con simulaciones, ejecución real bloqueada (ADR-014) |
| Ejecución de procesos externos | `adapters/process.py` | ✅ Implementado (no es un sandbox; ADR-011, ADR-013) |
| Evidencias y logs estructurados | `core/evidence.py` | ✅ Implementado (sin retención ni firma, fase 5) |
| CLI | `cli.py` | ✅ Implementado |
| Herramientas externas (MCP) | — | Planificado (fase 4) |
| Workflows | `workflows/` | Planificado (fase 4) |
| Aislamiento de ejecutores | — | Planificado (fase 5) |
| Skills | `skills/` | Planificado (fase 7) |

## Flujo de una tarea

```text
RECEIVED → VALIDATING → AUTHORIZING → [AWAITING_APPROVAL] → DISPATCHED → VALIDATING_RESULT
        → RECORDING_EVIDENCE → COMPLETED | FAILED | BLOCKED | REQUIRES_REVIEW
```

1. **Validar** la tarea: versión del contrato y esquema (`INVALID_TASK`, `UNSUPPORTED_CONTRACT_VERSION`).
2. **Resolver** el adaptador en el registro (`ADAPTER_NOT_FOUND`).
3. **Autorizar** con `PolicyEngine`: proyecto, adaptador, operación, capacidades y recursos.
4. **Aprobación** para `WRITE` y `DESTRUCTIVE`: buscada en el `ApprovalProvider`, vinculada a la huella exacta de la tarea y de un solo uso.
5. **Punto de control de evidencia:** si no se puede registrar la autorización, no se despacha.
6. **Despachar** al adaptador con un `ExecutionContext`.
7. **Validar el resultado** (`AdapterResponse`) como dato no confiable.
8. **Registrar** la evidencia y devolver un `TaskResult` normalizado.

Una tarea bloqueada nunca llega al adaptador. `WRITE` y `DESTRUCTIVE` nunca terminan en
`COMPLETED`: el éxito técnico no confirma el efecto externo (ADR-010).

## Límites y reglas

- **Dirección de dependencias:** `core` importa solo `adapters.base` y `adapters.registry`, nunca un
  adaptador concreto. La CLI es quien registra `MockAdapter` y, solo con `--adapter-config`,
  `CursorAdapter` con `BlockedProcessRunner`. Una prueba lo comprueba.
- **Agnosticismo del agente:** nada en `core`, `contracts` ni `security` menciona Cursor, Figma, Claude
  ni el adaptador simulado. El paquete no importa módulos de red, y `subprocess` solo en
  `adapters/process.py` (ADR-011).
- **Límite de confianza:** la respuesta del adaptador se valida contra un esquema, sus identificadores
  deben coincidir con la ejecución y sus mensajes se limpian. Nunca se ejecuta ni se trata como instrucciones.
- **Seguridad en código:** la política se evalúa antes del despacho. Los prompts no son controles.
- **La política no es un sandbox:** no impide que un ejecutor externo exceda sus instrucciones una vez despachada la tarea (fase 5).
- **Sin reintentos:** ninguna operación se reintenta; una escritura fallida termina en `REQUIRES_REVIEW`.

## Límites de la implementación actual

- Estado en memoria por ejecución: sin persistencia, sin reanudación y sin tareas en espera de aprobación.
- Tiempo límite comprobado después de la ejecución para adaptadores en proceso; los procesos externos
  sí se interrumpen (`ProcessRunner`, ADR-013).
- Cursor CLI: ejecución real bloqueada; forma del JSON de salida pendiente de verificar (ADR-012).
- Aprobaciones simuladas, sin identidad, autenticación ni persistencia.
- Evidencias sin retención, rotación ni firma; el log JSONL no se rota.

## Decisiones de arquitectura pendientes

| Decisión | Necesaria para |
|---|---|
| Cómo invoca Claude Code al motor (CLI, servidor MCP o ambos) | Fase 3 |
| Cómo se aíslan los procesos ejecutores (la interrupción ya está decidida en ADR-013) | Fase 5 |
| Habilitación operativa de Cursor CLI (sustituye la decisión 1 de ADR-014) | Fase 5 |
| Vínculo persistente entre una escritura y su verificación | Fases 4 y 5 |
| Identidad y persistencia de las aprobaciones humanas | Fase 5 |
| Ubicación por defecto de la configuración global | Fase 6 |

Las decisiones ya tomadas están en [docs/decisions/](docs/decisions/) (ADR-001 a ADR-016).
