# ADR-018: Planes, límites de orquestación y solicitudes de aprobación

- **Estado:** Aceptado
- **Fecha:** 2026-12-04

## Contexto

Un orquestador necesita encadenar tareas, saber qué falta, pedir aprobaciones a una persona y
detenerse con seguridad. El motor procesa una tarea por ejecución, no conserva estados en pausa
(`AWAITING_APPROVAL` es transitorio) y solo acepta aprobaciones simuladas por archivo (ADR-010).

## Decisión

### Plan

- Contrato nuevo `plan` (`contract_version` `1.0`, ADR-008): objetivo, `plan_id`, pasos con la
  tarea completa, `depends_on`, `expected_result`, `success_criteria`, `requires_approval`, y
  `stop_conditions`. Sin campos adicionales.
- `depends_on` solo puede apuntar a pasos anteriores: no hay ciclos ni planes recursivos.
- El plan **no concede permisos**. `validate-plan` anticipa la autorización de cada tarea con la
  política del motor; `run-step` vuelve a pasar cada tarea por el motor completo.
- `requires_approval` debe coincidir con la política: declarar `false` en una escritura invalida
  el plan.
- Los errores de plan usan `INVALID_TASK` para no modificar la enumeración de códigos compartida.

### Ejecución por pasos

- `run-step` ejecuta **un** paso, secuencialmente, con un cerrojo por plan. Sin paralelismo.
- Un paso solo se ejecuta si sus dependencias están completas. Una escritura ejecutada pero sin
  verificar solo satisface a un paso `VERIFY` que la cubra; el resto espera a esa verificación.
- Un paso despachado (ejecución distinta de `NOT_EXECUTED`) **nunca** se reenvía: no hay reintentos
  automáticos. Solo se reenvía un paso que el motor bloqueó sin ejecutar, por ejemplo tras una
  aprobación: es la recuperación de una tarea pendiente.
- Un plan iniciado no cambia: su huella se registra en el primer paso (`plan_changed`).
- Cada intento queda registrado (`attempts/NNNN.json`) con plan, paso, tarea, huella, `run_id`,
  estado, códigos de error, solicitud y aprobación, y una clasificación `next_action`/`reason`.

### Límites

- Archivo propio `orchestration.toml` (`config_version` `1.0`), como `cursor.toml` (ADR-016), para no
  cambiar `project-config`. Campos: `max_tasks`, `max_steps`, `max_duration_seconds`,
  `allowed_operations`, `resources` y `approvals.ttl_seconds`.
- Los límites solo **reducen** la política del proyecto; `DESTRUCTIVE` nunca se orquesta.
- Los límites efectivos quedan vinculados al plan en su primer paso (su huella se guarda en
  `plan.json`); un paso posterior con otros límites, o sin `--limits`, se rechaza (`limits_changed`).
- Sin archivo se aplican valores por defecto documentados. La CLI nunca busca archivos.

### Aprobaciones

- `request-approval` registra una solicitud vinculada a la huella de la tarea con todo lo que una
  persona necesita ver (objetivo, operación, proyecto, recursos, cambios esperados, riesgos, huella
  y validez). No concede nada.
- Las solicitudes de una misma tarea se numeran (`req-<huella>-NN`). Se crea una nueva solo si la
  anterior caducó sin decisión o su aprobación caducó sin usarse; un rechazo o una aprobación ya
  usada son definitivos para esa tarea exacta. `request-approval` también rechaza un plan iniciado
  con otros límites (`limits_changed`), porque la validez de la aprobación forma parte de ellos.
- `decide-approval` registra **una** decisión por solicitud. Exige terminal interactivo, que se
  teclee el inicio de la huella y que quien decide no sea quien pidió. Si acepta, genera un
  `Approval` estándar que el motor comprueba con las reglas existentes (vínculo, caducidad y uso
  único con `FileApprovalLedger`).
- No hay base de datos: archivos de solo escritura (`O_EXCL`) bajo la raíz de evidencias.

## Alternativas consideradas

- **Bucle de plan completo dentro del motor:** impediría que el orquestador interprete cada
  resultado y pida aprobaciones a mitad de plan.
- **Estado `AWAITING_APPROVAL` persistente en el motor:** cambiaría el ciclo de vida y los
  contratos de evidencia; volver a ejecutar el paso bloqueado ofrece la misma recuperación.
- **Límites en `project-config`:** obligaría a subir la versión del contrato de configuración.
- **Base de datos para solicitudes:** innecesaria para un flujo secuencial y local.

## Consecuencias

- Positivas: límites, no repetición y vínculo de aprobaciones se aplican en código; cada ejecución
  queda correlacionada con su plan y su aprobación.
- Negativas: la aprobación local no es una frontera de seguridad. El orquestador se ejecuta con el
  mismo usuario y puede llegar a los mismos archivos y comandos (por ejemplo, simulando un
  terminal). Es una demostración del flujo hasta la separación de privilegios de la fase 5.
- Un cerrojo huérfano tras una caída deja el plan en `plan_busy` hasta que una persona lo retire.
