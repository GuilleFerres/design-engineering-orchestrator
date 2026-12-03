# Arquitectura

> **Estado:** arquitectura objetivo. En la fase 0 solo existen los límites del paquete; cada componente
> indica la fase que lo implementa.

## Resumen

Tres roles estrictamente separados:

1. **Orquestador (Claude Code):** razona, planifica, decide, delega y supervisa. Nunca accede
   directamente a los ejecutores ni a las herramientas externas; se comunica con el motor.
2. **Motor (Python):** determinista. Valida contratos, aplica permisos y aprobaciones, despacha
   tareas a los adaptadores, valida resultados y registra evidencias.
3. **Ejecutores (mediante adaptadores):** realizan el trabajo (el primero: Cursor CLI con Figma MCP).
   Su salida es un dato no confiable hasta que el motor la valida.

```mermaid
flowchart LR
    O[Claude Code<br/>orquestador] -- contrato de tarea JSON --> E
    subgraph E[Motor Python]
      C[contracts] --> S[security<br/>política + aprobación]
      S --> K[core<br/>ciclo de vida]
      K --> A[adapters]
      K --> V[validación]
      K --> L[observabilidad<br/>logs + evidencias]
    end
    A -- límite de proceso --> X[Agente ejecutor<br/>Cursor CLI]
    X -- MCP --> F[(Figma)]
    X -- salida no confiable --> A
    E -- contrato de resultado JSON --> O
    P[configuración del proyecto] --> E
    SK[Design Engineering skills] -. referenciadas .-> O
```

## Responsabilidades

| Responsabilidad | Responsable | Ubicación | Fase |
|---|---|---|---|
| Orquestación y razonamiento | Claude Code | fuera del motor; punto de integración en la fase 3 | 3 |
| Motor de ejecución | Python | `design_orchestrator/core` | 1 |
| Agentes ejecutores | Adaptadores independientes | `design_orchestrator/adapters` | 2 |
| Comunicación | Contratos JSON + JSON Schema | `design_orchestrator/contracts`, `design_orchestrator/schemas` | 1 |
| Herramientas externas | Servidores MCP, usados por los ejecutores | configurados por proyecto; el core nunca los llama directamente | 4 |
| Configuración | Valores globales por defecto + archivo por proyecto | `design_orchestrator/templates` (plantilla), repositorio consumidor (archivo) | 1 (mínima), 6 |
| Seguridad | Permisos, aislamiento y aprobación | `design_orchestrator/security` | 1 (denegación por defecto), 5 |
| Validación | Comprobación de resultados frente a contratos y efectos esperados | `design_orchestrator/core` (inicialmente) | 1, 4 |
| Observabilidad | Logs estructurados y evidencias, con secretos ocultos | `design_orchestrator/core` (inicialmente) | 1 (mínima), 5 |
| Conocimiento especializado | Skills independientes | externas; referenciadas desde `design_orchestrator/skills` | 7 |
| Workflows | Procedimientos de varios pasos | `design_orchestrator/workflows` | 4 |

## Límites y reglas

- **Dirección de dependencias:** `core` depende de las interfaces de `contracts` y `security`;
  `adapters` depende de `contracts`; `core` nunca importa un adaptador concreto por su nombre
  (los adaptadores se registran).
- **Agnosticismo del agente:** nada en `core`, `contracts` ni `security` puede hacer referencia a
  Cursor, Figma ni a ningún framework de un proyecto consumidor.
- **Límite de confianza:** todo lo que vuelve de un ejecutor al motor se interpreta como dato, se
  valida contra un esquema y nunca se ejecuta ni se trata como instrucciones.
- **Seguridad en código:** el motor aplica los permisos antes del despacho. Las instrucciones de los
  prompts a los agentes son orientación, nunca el control.
- **Sin E/S oculta:** el motor solo realiza escrituras externas a través de un adaptador, tras las
  comprobaciones de política y aprobación, y registra evidencia de cada intento.
- **Verificación de escrituras:** una escritura fallida o ambigua se verifica (releyendo el estado)
  antes de cualquier reintento.

## Ciclo de vida de una tarea (objetivo, fase 1)

```text
recibida → validada → autorizada (política + aprobación) → despachada → resultado recibido
        → resultado validado → evidencia registrada → completada | fallida | requiere_revisión
```

Un rechazo en cualquier paso termina la tarea con un motivo registrado; nada se reintenta a ciegas.

## Decisiones de arquitectura pendientes

| Decisión | Necesaria para |
|---|---|
| Cómo invoca Claude Code al motor (CLI, servidor MCP o ambos) | Fase 3 (se asume CLI en las fases 1 y 2) |
| Esquema de versionado de contratos y política de compatibilidad | Fase 1 |
| Formato y ubicación de las evidencias en los proyectos consumidores | Fase 1 (mínimo), fase 5 |
| Mecanismo de aislamiento de los procesos ejecutores (worktree, contenedor, sandbox) | Fase 5 |
| Formato del archivo de configuración (TOML es el candidato legible con la biblioteca estándar) | Fase 1 |

Las decisiones ya tomadas están registradas en [docs/decisions/](docs/decisions/).
