# CLI `design-orchestrator`

Se instala con el paquete (`pip install -e ".[dev]"`) y también puede ejecutarse con
`python -m design_orchestrator`.

> **Fase 3:** `run` y `run-step` usan el adaptador simulado `MockAdapter` y, solo con
> `--adapter-config`, el adaptador `cursor` con la **ejecución real bloqueada**. Las aprobaciones son
> simuladas y locales. No ejecuta agentes reales ni accede a la red. Los comandos de orquestación son
> genéricos (ADR-017, ADR-018); su uso desde Claude Code se describe en `docs/orchestration/`.

## Comandos

| Comando | Qué hace |
|---|---|
| `design-orchestrator --help` | Ayuda (texto) |
| `design-orchestrator --version` | Versión (texto) |
| `design-orchestrator validate-task [ARCHIVO\|-]` | Valida una tarea y muestra su huella |
| `design-orchestrator validate-config PROYECTO.toml [--global-config GLOBAL.toml]` | Valida y combina la configuración y muestra la configuración efectiva |
| `design-orchestrator run [ARCHIVO\|-] --config PROYECTO.toml [--global-config GLOBAL.toml] [--approvals APROBACIONES.json] [--adapter-config CURSOR.toml]` | Ejecuta una tarea; `--adapter-config` registra además el adaptador `cursor` (ejecución real bloqueada) |
| `design-orchestrator cursor-doctor --adapter-config CURSOR.toml` | Diagnostica la instalación de Cursor CLI ejecutando solo `--version` y `--help` |
| `design-orchestrator capabilities --config PROYECTO.toml [OPCIONES]` | Muestra proyecto, adaptadores (simulado o bloqueado), límites y raíz de evidencias. No escribe nada |
| `design-orchestrator validate-plan [PLAN\|-] --config PROYECTO.toml [OPCIONES]` | Valida un plan y anticipa la autorización de cada paso. No ejecuta nada |
| `design-orchestrator run-step PLAN --step ID --config PROYECTO.toml [OPCIONES]` | Envía un paso al motor; nunca reintenta un paso ya despachado |
| `design-orchestrator plan-status PLAN --config PROYECTO.toml [OPCIONES]` | Intentos, aprobaciones y siguiente paso ejecutable. No escribe nada |
| `design-orchestrator request-approval PLAN --step ID --config PROYECTO.toml [--requested-by NOMBRE] [OPCIONES]` | Registra una solicitud de aprobación para una persona. No concede nada |
| `design-orchestrator decide-approval SOLICITUD (--approve\|--reject) --by NOMBRE --config PROYECTO.toml` | Una **persona**, en un terminal interactivo, registra su única decisión |
| `design-orchestrator show-evidence RUN_ID --config PROYECTO.toml` | Muestra la evidencia de una ejecución del proyecto configurado |
| `design-orchestrator list-workflows` | Lista los workflows: identificador, versión, impacto y entradas. No lee configuración |
| `design-orchestrator build-plan --workflow ID --project-id ID [--adapter ID] --input NOMBRE=VALOR... [--input-json NOMBRE=JSON...]` | Genera el plan de un workflow (adaptador por defecto: `figma-sim`). No concede ni ejecuta nada. `--input` siempre pasa texto; `--input-json` pasa una cadena, un número o un booleano JSON (por ejemplo, `value=8` o `value=true`) |

`OPCIONES` de orquestación: `--global-config GLOBAL.toml`, `--limits ORQUESTACION.toml` (límites;
valores por defecto si se omite), `--adapter-config CURSOR.toml` y `--figma-fixture FIXTURE.json`
(registra el adaptador simulado `figma-sim`, que trabaja sobre ese archivo local y lo modifica con las
escrituras simuladas; también en `run`). `decide-approval` y `show-evidence` solo aceptan `--config`
y `--global-config`.

`-` (o no indicar archivo) lee de la entrada estándar. Las entradas mayores de 1 MiB se rechazan.
La tarea y `--approvals` no pueden leerse ambas de la entrada estándar (código 2).

## Salida

- **stdout:** exactamente un documento JSON por comando (`--help` y `--version` imprimen texto).
  `run` imprime un `TaskResult`. Los errores de uso (código 2) no imprimen nada en stdout.
- **stderr:** diagnósticos con el prefijo `design-orchestrator: `, nunca JSON de resultado ni trazas
  de error (podrían contener secretos).

## Códigos de salida

| Código | Significado |
|---|---|
| 0 | Correcto: entrada válida o tarea `COMPLETED` |
| 1 | Error interno |
| 2 | Uso incorrecto de la CLI (argumentos) |
| 3 | Entrada no válida: tarea, configuración, aprobaciones, versión no soportada o archivo ilegible |
| 4 | Tarea `BLOCKED` (política, aprobación o adaptador) |
| 5 | Tarea `FAILED` en la ejecución |
| 6 | Tarea `REQUIRES_REVIEW` (por ejemplo, escritura pendiente de verificación) |

## Aprobaciones simuladas

`--approvals` recibe un array JSON de documentos `Approval`. Se cargan en memoria, sin identidad ni
autenticación, y la CLI lo advierte en stderr. **No es un mecanismo de aprobación humana seguro.**

Cada aprobación se puede usar una sola vez: su uso queda marcado en
`<raíz de evidencias>/<project_id>/approvals-used/`, así que repetir el mismo `run` con la misma
aprobación termina en `BLOCKED` con `INVALID_APPROVAL` (código 4). Si el archivo de aprobaciones no
es válido, no se ejecuta nada y no se genera evidencia (código 3).

## Adaptador Cursor CLI

- Sin `--adapter-config`, una tarea con `"adapter": "cursor"` termina en `BLOCKED` con
  `ADAPTER_NOT_FOUND` (código 4): el adaptador está deshabilitado por defecto.
- Con `--adapter-config`, la configuración se valida (código 3 si no es válida, sin ejecutar nada) y
  el adaptador se registra con `BlockedProcessRunner`: la tarea termina en `FAILED` con
  `EXECUTION_FAILED` `[cursor.real_execution_blocked]` (código 5), o `[cursor.not_installed]` si el
  ejecutable no existe. No se lanza ningún proceso.
- `cursor-doctor` imprime un informe JSON (`ok`, `version`, `checks`, `inference_performed: false`,
  `real_execution: "blocked"`); código 0 si todas las comprobaciones pasan, 5 si alguna falla, 3 si
  la configuración no es válida. La autenticación no se comprueba (requiere comunicación externa).

Detalles: [adapters/cursor.md](adapters/cursor.md).

## Evidencias

Se guardan en `evidence.root` de la configuración o, por defecto, en
`$XDG_STATE_HOME/design-orchestrator/evidence/<project_id>/`. La ruta se muestra en stderr y en
`evidence_ref`.

## Ejemplo

```bash
design-orchestrator run examples/tasks/write-document.json \
  --config examples/projects/demo-docs/design-orchestrator.toml \
  --global-config examples/global/global.toml \
  --approvals examples/approvals/write-document.json
# exit 6: REQUIRES_REVIEW, verification_status PENDING
```

## Orquestación por planes (fase 3)

Un plan (contrato `plan` 1.0) es una lista secuencial de tareas completas. No concede permisos:
`run-step` envía cada tarea al motor, que la autoriza de nuevo. Guía completa:
[docs/orchestration/README.md](orchestration/README.md).

En zsh, escribe `${=C}` en lugar de `$C` para que se separen las opciones.

```bash
C="--config examples/projects/demo-docs/design-orchestrator.toml --limits examples/projects/demo-docs/orchestration.toml"
design-orchestrator validate-plan examples/orchestration/plans/cd-write.json $C
design-orchestrator run-step examples/orchestration/plans/cd-write.json --step s1 $C
design-orchestrator run-step examples/orchestration/plans/cd-write.json --step s2 $C
design-orchestrator request-approval examples/orchestration/plans/cd-write.json --step s2 $C
```

Una persona decide en su propio terminal:

```bash
design-orchestrator decide-approval <request_id> --approve --by "<nombre>" --config examples/projects/demo-docs/design-orchestrator.toml
```

Después:

```bash
design-orchestrator run-step examples/orchestration/plans/cd-write.json --step s2 $C
design-orchestrator run-step examples/orchestration/plans/cd-write.json --step s3 $C
```

Resultados esperados, en orden: `validate-plan` sale con 0; `run-step s1`, con 0 y `next_action`
`continue`; el primer `run-step s2`, con 4 y `request_approval`; tras la aprobación, `run-step s2`
sale con 6 y `verify`; `run-step s3`, con 0 y `done`.

Salida de `run-step`: `plan_id`, `step_id`, `submitted`, `attempt`, `next_action` (`continue`,
`verify`, `request_approval`, `await_approval`, `stop`, `done`), `reason`, `review_required`,
`approval_request_id`, `result` (el `TaskResult`, o `null` si no se envió) y `errors`.

Códigos de salida de los comandos de orquestación:

| Comando | 0 | 3 | 4 | otros |
|---|---|---|---|---|
| `capabilities`, `plan-status`, `show-evidence` | correcto | configuración, plan o identificador inválido o inexistente | — | — |
| `validate-plan` | plan válido y autorizado | plan o configuración inválidos | algún paso no autorizado | — |
| `run-step` | como `run` | plan o paso inválido | no enviado (límite, límites cambiados, dependencia, paso ya despachado, plan cambiado, rechazo, `record_failed` antes del despacho) o `BLOCKED` | 5 y 6 como `run`; 6 también para `outcome_unknown`, `state_corrupt` y `record_failed` tras el despacho; 1 para `state_unavailable` |
| `request-approval` | solicitud registrada o existente | plan inválido, paso sin aprobación necesaria o nombre de solicitante no válido | plan no autorizado, `plan_changed` o `limits_changed` | — |
| `decide-approval` | decisión registrada | solicitud inexistente | sin terminal interactivo, confirmación incorrecta, autoaprobación, caducada o ya decidida | — |

Todos los comandos de orquestación responden a un estado ilegible con JSON (`reason`,
`review_required`, `errors`) y sin trazas: `state_corrupt` (exit 6) si un registro está truncado o es
incoherente, `state_unavailable` (exit 1) si no se puede leer o escribir, e `internal_error`
(exit 1) ante cualquier otro fallo inesperado.

Los registros de orquestación (planes, intentos, solicitudes y decisiones) se guardan bajo la raíz de
evidencias del proyecto, se crean una sola vez y de forma atómica, y la intención de cada intento se
registra antes del despacho (ADR-019).

## Workflows de Figma, simulados (fase 4)

Los workflows generan planes (ADR-020). En esta fase el único ejecutor de Figma es `figma-sim`, que
trabaja sobre una **copia** de un fixture JSON local; nunca accede a Figma ni a la red.

```bash
cp examples/figma/design-file.json /tmp/design-file.json
C="--config examples/projects/demo-figma/design-orchestrator.toml --limits examples/projects/demo-figma/orchestration.toml --figma-fixture /tmp/design-file.json"
design-orchestrator build-plan --workflow figma-update-text --project-id demo-figma \
  --input file_key=FILEKEY1 --input node_id=1:2 --input text=Hola > /tmp/plan.json
design-orchestrator validate-plan /tmp/plan.json $C
design-orchestrator run-step /tmp/plan.json --step read $C
design-orchestrator request-approval /tmp/plan.json --step write $C
# una persona: design-orchestrator decide-approval <request_id> --approve --by "<nombre>" --config ...
design-orchestrator run-step /tmp/plan.json --step write $C
design-orchestrator run-step /tmp/plan.json --step verify $C
```

Para una variable numérica o booleana usa `--input-json value=8` o `--input-json value=true`: con
`--input value=8` el valor se escribiría como el texto `"8"`.

Genera el plan una sola vez: cada `build-plan` lleva otra `created_at` y un plan ya empezado no puede
cambiar. Si lo releído no coincide con lo esperado, `verify` termina en `REQUIRES_REVIEW` y no se
reintenta.
