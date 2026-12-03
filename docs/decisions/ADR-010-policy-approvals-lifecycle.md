# ADR-010: Política, aprobaciones y ciclo de vida de las tareas

- **Estado:** Aceptado
- **Fecha:** 2026-12-03
- **Desarrolla:** ADR-005

## Contexto

ADR-005 fija la seguridad por defecto. La fase 1 necesita una implementación concreta y
determinista de la autorización, de las aprobaciones y de los estados de una tarea, sin identidad
real ni persistencia.

## Decisión

**PolicyEngine** (determinista, antes del despacho; devuelve la primera denegación):

1. El proyecto de la tarea coincide con el configurado (`PERMISSION_DENIED`).
2. El adaptador solicitado es el configurado (`PERMISSION_DENIED`); si no está registrado, `ADAPTER_NOT_FOUND`.
3. La operación está permitida en la configuración efectiva (`PERMISSION_DENIED`).
4. El adaptador declara la operación y los tipos de recurso (`UNSUPPORTED_OPERATION`).
5. Cada recurso está autorizado por una regla que concede esa operación (`PERMISSION_DENIED`).

`WRITE` y `DESTRUCTIVE` requieren siempre aprobación. `DESTRUCTIVE` no está permitida por defecto.

**Aprobaciones.** Se obtienen solo a través de un `ApprovalProvider`; una tarea no puede contener
su propia aprobación (el campo no existe en el contrato). Una aprobación queda vinculada al
identificador de la tarea, a su huella SHA-256, al proyecto, a la operación, a los recursos y a una
caducidad, y es de un solo uso. En la fase 1 solo existe `InMemoryApprovalProvider`, una
**simulación** sin identidad ni autenticación: no es una aprobación humana segura. El uso único se
aplica en memoria y, en la CLI, también entre ejecuciones mediante un registro de aprobaciones usadas
bajo la raíz de evidencias (`approvals-used/`, creación atómica). Si ese registro no se puede
escribir, la tarea termina en `BLOCKED` con `EVIDENCE_ERROR` y no se despacha. Dos raíces de
evidencias distintas no comparten registro.

**Ciclo de vida.** Máquina de estados explícita:

```text
RECEIVED → VALIDATING → AUTHORIZING → [AWAITING_APPROVAL] → DISPATCHED → VALIDATING_RESULT
        → RECORDING_EVIDENCE → COMPLETED | FAILED | BLOCKED | REQUIRES_REVIEW
```

Cualquier estado previo al despacho puede ir directamente a `RECORDING_EVIDENCE`; todas las
ejecuciones pasan por `RECORDING_EVIDENCE` y los estados terminales no tienen salidas.
`WRITE` y `DESTRUCTIVE` **no pueden terminar en `COMPLETED`**: el éxito técnico del adaptador no
confirma el efecto externo, así que terminan en `REQUIRES_REVIEW` con `verification_status = PENDING`.
Una escritura fallida también termina en `REQUIRES_REVIEW` (pudo tener efectos). No hay reintentos.
`COMPLETED` exige además conocer la operación de una tarea validada.

**Identificadores de recurso.** Son genéricos y pueden usar `/` como separador, pero no pueden
empezar por `/`, contener `//` ni segmentos `.` o `..`, para que una regla de prefijo como `docs/*`
no autorice `docs/../otro`.

**Tiempo límite.** Los adaptadores en proceso no pueden interrumpirse; si la ejecución supera el
tiempo límite se descarta el resultado (`EXECUTION_TIMEOUT`). La interrupción real llega con los
adaptadores de proceso externo (fase 2).

## Alternativas consideradas

- **Aprobación incluida en la tarea:** el orquestador podría aprobarse a sí mismo.
- **Aprobación vinculada solo al identificador de tarea:** permitiría modificar la tarea tras aprobarla.
- **Considerar `COMPLETED` una escritura con éxito técnico:** confunde ejecución con verificación.
- **Persistir y reanudar tareas en espera de aprobación:** necesario más adelante, fuera del alcance de la fase 1.

## Consecuencias

- Positivas: autorización auditable y probada; ninguna tarea bloqueada llega al adaptador.
- Negativas: sin reanudación, una tarea sin aprobación termina en `BLOCKED` y debe reenviarse; la
  verificación de una escritura es una tarea `VERIFY` independiente sin vínculo persistente con ella.
- Límite: la política del motor no es un sandbox y no garantiza que un ejecutor externo respete los límites una vez despachada la tarea.
