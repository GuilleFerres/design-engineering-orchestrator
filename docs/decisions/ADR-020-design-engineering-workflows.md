# ADR-020: Workflows de Design Engineering

- **Estado:** Aceptado
- **Fecha:** 2026-12-09

## Contexto

La fase 4 introduce los primeros workflows que leen, escriben y verifican Figma a través de un
ejecutor. El motor ya ofrece tareas, planes secuenciales, aprobaciones y la regla de no dar por
terminada una escritura sin `VERIFY` (ADR-010, ADR-018). Falta una forma repetible de producir
esos planes sin que cada orquestador los escriba a mano, y sin que el workflow decida nada que
deba decidir el motor.

Directriz de la fase: «Claude razona y planifica; el motor valida y autoriza; el adaptador ejecuta».

## Decisión

- Un **workflow** es un generador determinista de planes (`plan` 1.0, ADR-018): recibe entradas
  con nombre, las valida y devuelve un plan. **No concede permisos, no ejecuta nada y no guarda
  estado.** El plan que produce pasa por `validate-plan` y por el motor como cualquier otro.
- Cada workflow tiene un identificador y una **versión** (`MAJOR.MINOR`). Cada tarea que genera
  lleva `workflow {id, version}` (contrato `task` 1.1, ADR-021) para que la evidencia registre de
  qué workflow procede.
- Cada workflow declara una **clase de impacto**:

  | Clase | Significado | Pasos que genera |
  |---|---|---|
  | `read` | Solo lectura | `READ` con herramientas de lectura |
  | `local_write` | Escritura localizada en un recurso concreto (un nodo) | `READ` → `WRITE` (aprobación) → `VERIFY` con lo esperado |
  | `shared_write` | Escritura sobre un recurso compartido (una variable usada por otros nodos o archivos) | igual que `local_write`; la solicitud de aprobación marca el recurso como compartido |

  La clase es descriptiva para el orquestador y la persona. La autorización efectiva la calcula el
  motor a partir de la operación, los recursos y el catálogo de herramientas (ADR-022), nunca de la
  clase declarada.
- Los workflows de escritura terminan siempre en un paso `VERIFY` que relee el recurso con una
  herramienta de lectura y compara lo observado con lo esperado (ADR-021). No hay reintentos.
- Ningún workflow genera operaciones `DESTRUCTIVE`.
- Workflows de esta fase: `figma-inspect` (`read`), `figma-update-text` (`local_write`) y
  `figma-set-variable` (`shared_write`). Viven en `workflows/`, fuera de los módulos agnósticos.
- Comandos: `list-workflows` (lista identificador, versión, impacto y entradas) y `build-plan`
  (genera el plan en JSON). Ninguno lee configuración ni concede nada.

## Alternativas consideradas

- **Lenguaje declarativo de plantillas de workflow:** más flexible, pero añade un intérprete y
  reglas de sustitución que habría que proteger. Tres workflows no lo justifican.
- **Workflows con estado propio y ejecución integrada:** duplicaría el runner de planes (ADR-018,
  ADR-019) y mezclaría planificación y ejecución.
- **Una clase de operación nueva para escritura compartida:** rompería la enumeración compartida de
  todos los contratos (ADR-008). Se expresa con el catálogo y una regla de recurso propia (ADR-022).

## Consecuencias

- Positivas: planes reproducibles y revisables; la separación entre planificar, autorizar y ejecutar
  se mantiene; el orquestador puede seguir escribiendo planes a mano.
- Negativas: cada workflow nuevo es código revisado y versionado, no configuración.
