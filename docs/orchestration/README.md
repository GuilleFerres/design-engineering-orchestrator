# Orquestación (fase 3)

Cómo un orquestador, en particular Claude Code con la skill `design-orchestrator`, usa el motor para
llevar un objetivo de principio a fin. Decisiones: [ADR-017](../decisions/ADR-017-claude-code-integration-mechanism.md)
y [ADR-018](../decisions/ADR-018-plans-limits-and-approval-requests.md).

**Claude razona; el motor autoriza.** El orquestador propone; cada tarea pasa por la política, las
aprobaciones y el registro del motor.

## Flujo

```text
persona: /design-orchestrator <objetivo>
  └─ capabilities                   proyecto, adaptadores, límites (o detenerse si falta configuración)
  └─ plan JSON                      escrito por el orquestador; no concede permisos
  └─ validate-plan                  estructura + autorización anticipada de cada paso
  └─ run-step --step s1 … sN        un paso cada vez → Engine.submit → next_action
        ├─ request_approval  → request-approval → la persona ejecuta decide-approval → run-step otra vez
        ├─ verify            → run-step del VERIFY que depende de la escritura
        └─ stop / done       → informe con run_id y evidencias (show-evidence, plan-status)
```

## Configurar un proyecto

1. `design-orchestrator.toml`: configuración del proyecto (fase 1, `docs/architecture/configuration.md`).
2. `orchestration.toml` (opcional): límites. Ejemplo en `examples/projects/demo-docs/orchestration.toml`.

   | Campo | Por defecto | Máximo |
   |---|---|---|
   | `limits.max_tasks` (pasos por plan) | 10 | 50 |
   | `limits.max_steps` (intentos por plan) | 20 | 200 |
   | `limits.max_duration_seconds` (desde el primer paso) | 1800 | 86400 |
   | `limits.allowed_operations` | las del proyecto, sin `DESTRUCTIVE` | las del proyecto |
   | `limits.resources` (`{type, id}`, `*` final como prefijo) | sin restricción adicional | — |
   | `approvals.ttl_seconds` (validez de solicitud y aprobación) | 900 | 86400 |

3. `cursor.toml` (opcional): solo si el proyecto usa Cursor. Su ejecución real sigue bloqueada.

Los límites solo reducen permisos y quedan vinculados al plan en su primer paso: los pasos
siguientes deben usar los mismos límites (`limits_changed`). Una configuración ausente o inválida
detiene el proceso con el código 3 y no ejecuta nada.

## Formular peticiones

- Un objetivo concreto y verificable: «Cambiar el título de `doc-intro` a "Introducción" y
  verificarlo», no «mejorar la documentación».
- Si el proyecto no está en el directorio de trabajo, indica la configuración:
  `/design-orchestrator Resumir doc-intro --config ruta/design-orchestrator.toml`.
- El orquestador solo planifica dentro de lo que `capabilities` permite. Pedir algo fuera de ese
  alcance termina en una explicación, no en un cambio de configuración.

## Aprobaciones

1. El orquestador ejecuta `request-approval` y te muestra la solicitud: objetivo, operación,
   proyecto, recursos, cambios esperados, riesgos, huella y validez.
2. Tú decides **en tu propio terminal**:

   ```bash
   design-orchestrator decide-approval <request_id> --approve --by "<tu nombre>" --config <config>
   ```

   Para rechazarla, usa `--reject` en lugar de `--approve`.

   El comando muestra de nuevo la solicitud y te pide teclear los 12 primeros caracteres de la huella.
3. Avisas al orquestador; este comprueba `plan-status` y vuelve a ejecutar el paso.

Si nadie decide a tiempo, o la aprobación caduca sin usarse, `plan-status` muestra `expired` y el
orquestador pide una solicitud nueva. Reglas aplicadas en código: una decisión por solicitud, no se puede cambiar; la aprobación sirve solo
para esa tarea exacta (huella), caduca y es de un solo uso; quien pidió no puede decidir; un cambio en
la tarea exige otra solicitud.

**Es una demostración, no una frontera de seguridad.** El orquestador se ejecuta con tu usuario: puede
leer y escribir los mismos archivos y ejecutar los mismos comandos, incluso simular un terminal. Por
eso no hay escrituras reales en esta fase (ver `SECURITY.md`).

## Resultados y evidencias

- `run-step` devuelve el `TaskResult` del motor y una clasificación `next_action`/`reason`. Tabla
  completa: `skills/design-orchestrator/references/results.md`.
- `plan-status` lista intentos, aprobaciones y el siguiente paso ejecutable.
- `show-evidence <run_id>` muestra la evidencia de una ejecución del proyecto configurado (no de otros).

Correlación, bajo la raíz de evidencias de cada proyecto:

| Archivo | Contiene |
|---|---|
| `runs/<run_id>.json` | Evidencia del motor: tarea, huella, estados, autorización, `approval_id`, resultado. |
| `plans/<plan_id>/plan.json` | Huella del plan e inicio. |
| `plans/<plan_id>/attempts/NNNN.intent.json` | Escrito **antes** del despacho: paso, tarea, huellas, `run_id`, solicitud y aprobación. |
| `plans/<plan_id>/attempts/NNNN.json` | Resultado: lo anterior más estado, códigos y `next_action`. Si falta, el resultado es desconocido. |
| `plans/<plan_id>/lock` | Archivo del cerrojo del plan (`flock`); se queda en disco y no indica nada por sí mismo. |
| `approvals/requests/<request_id>.json` | Solicitud mostrada a la persona (incluye el objetivo de la tarea). |
| `approvals/decisions/<request_id>.json` | Decisión, quién y cuándo, y la `Approval` generada. |
| `approvals-used/<approval_id>` | Marca de uso único. |

No se guardan razonamientos, prompts, `parameters` ni datos devueltos por el ejecutor. Los registros
se crean una sola vez y de forma atómica (temporal, `fsync` y `link`); la CLI no ofrece forma de
modificarlos o borrarlos. Un registro truncado o incoherente detiene el plan con `state_corrupt`.

### Fallos e interrupciones (ADR-019)

| Situación | Qué pasa |
|---|---|
| No se puede registrar la intención | No se despacha nada (`record_failed`, exit 4). |
| El proceso muere tras despachar y antes de registrar el resultado | El paso queda en `outcome_unknown` y no se repite nunca. |
| No se puede registrar el resultado | `record_failed` (exit 6); el paso queda en `outcome_unknown`. |
| Escritura en `outcome_unknown` con un `VERIFY` que la cubre | Ese `VERIFY` puede ejecutarse; si verifica, la escritura cuenta como hecha. |
| Fallo del motor tras volver el adaptador (`engine_error`) | Cuenta como despachado: no se repite; una escritura así solo la comprueba un `VERIFY`. |
| Cualquier otro `outcome_unknown` | Revisión humana; si hace falta repetir, hace falta una tarea distinta (otro `task_id`), porque la aprobación se liga a la huella de la tarea. |
| Un proceso que ejecutaba un paso se cae | El sistema libera su cerrojo; el plan no se queda en `plan_busy`. |
| Un registro truncado, corrupto o incoherente | `state_corrupt` (exit 6) en todos los comandos; no se ignora ni se repara. |

Es como máximo un despacho por paso, **no** una ejecución exactamente una vez: tras un fallo entre
el efecto externo y su registro no se puede saber si la operación se completó. No es
almacenamiento a prueba de manipulación: cualquier proceso con el mismo usuario puede editarlos.

## Qué es real, simulado o pendiente

| Elemento | Estado |
|---|---|
| Comandos de orquestación, límites, registro y aprobaciones locales | Existen y están probados con simulaciones. |
| Registro previo al despacho, cerrojo `flock`, registros atómicos | Existen; probados con caídas simuladas y procesos locales (Linux). |
| Lecturas, escrituras y verificaciones | Simuladas con `MockAdapter`. |
| Cursor CLI | Adaptador probado con fixtures; ejecución real **bloqueada**. |
| Skill `design-orchestrator` | Existe; **no se ha probado en una sesión real de Claude Code**. |
| Aprobación con identidad y separación de privilegios | Pendiente (fase 5). |
| Escrituras reales | Pendientes de la separación de privilegios. |

Ejemplos A–H: `skills/design-orchestrator/references/examples.md`. Instalación de la skill:
[skill-installation.md](skill-installation.md).
