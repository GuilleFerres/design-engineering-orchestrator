# ADR-001: Arquitectura modular y separación de responsabilidades

- **Estado:** Aceptado
- **Fecha:** 2026-12-03

## Contexto

El sistema debe orquestar agentes de IA para Design Engineering en varios proyectos, empezar con un
ejecutor (Cursor CLI) y una herramienta externa (Figma MCP), y más adelante incorporar otros
ejecutores, herramientas, workflows y skills. Mezclar razonamiento, ejecución y acceso a
herramientas en un único componente haría imposible probar las garantías de seguridad y convertiría
cada nuevo ejecutor en una reescritura.

## Decisión

Separar las responsabilidades en componentes independientes con límites explícitos:

| Responsabilidad | Componente |
|---|---|
| Orquestación y razonamiento | Claude Code (fuera del motor) |
| Ejecución | `core` del motor en Python |
| Agentes ejecutores | `adapters`, uno por agente |
| Comunicación | `contracts` JSON validados con JSON Schema |
| Herramientas externas | Servidores MCP, usados por los ejecutores |
| Configuración | Valores globales por defecto + configuración por proyecto |
| Seguridad | Política de `security`, aplicada por el motor |
| Validación y observabilidad | El motor, que produce logs y evidencias |
| Conocimiento especializado | Skills independientes, referenciadas y no incrustadas |

`core`, `contracts` y `security` no deben depender de ningún agente, herramienta ni framework de un
proyecto consumidor concretos. No se utiliza ningún framework de orquestación externo (LangChain,
LangGraph, CrewAI).

## Alternativas consideradas

- **Un script orquestador por proyecto:** el inicio más rápido, pero no es reutilizable ni ofrece un límite de seguridad aplicable.
- **Adoptar un framework de agentes (LangChain / LangGraph / CrewAI):** aporta abstracciones, pero añade
  dependencias pesadas, acopla el motor al modelo de agentes del framework y oculta un flujo de
  control que debe ser auditable.
- **Permitir que Claude Code llame directamente a los ejecutores:** más simple, pero los permisos
  dependerían de los prompts, que no son un control de seguridad.

## Consecuencias

- Positivas: cada componente se puede probar de forma aislada; los nuevos ejecutores y workflows no
  modifican el core; las comprobaciones de seguridad se concentran en un único punto auditable.
- Negativas: más estructura inicial y diseño de contratos antes de tener funcionalidades visibles; los contratos deben versionarse.
- Seguimiento: política de versionado de contratos (fase 1).
