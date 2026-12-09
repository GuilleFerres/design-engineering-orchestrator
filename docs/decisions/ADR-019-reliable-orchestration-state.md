# ADR-019: Estado de orquestación fiable: intentos con registro previo, cerrojos del sistema y registros atómicos

- **Estado:** aceptado
- **Fecha:** 2026-12-04
- **Fase:** 3 (DEO-004-R)
- **Complementa:** ADR-018 (no lo sustituye: planes, límites y aprobaciones no cambian)

## Contexto

La revisión de la fase 3 detectó tres defectos de fiabilidad en el estado de orquestación
(`orchestration/store.py` y `orchestration/runner.py`):

1. **Escrituras duplicadas.** El intento se registraba *después* del despacho. Si el proceso moría,
   o fallaba la escritura del registro, entre ambos momentos, no quedaba constancia y un `run-step`
   posterior volvía a enviar la tarea, incluida una escritura.
2. **Cerrojos huérfanos.** El cerrojo era un archivo creado con `O_EXCL` y borrado al terminar. Una
   caída lo dejaba en disco y el plan quedaba en `plan_busy` para siempre.
3. **Registros no atómicos.** Los registros se creaban con `O_EXCL` y después se escribían. Un fallo
   a mitad dejaba un archivo vacío o truncado que no se podía leer ni sustituir, y algunos comandos
   terminaban con error interno (código 1) sin JSON.

## Decisión

### 1. Intentos con registro previo (*write-ahead*)

Cada intento tiene dos registros de solo escritura:

| Archivo | Cuándo | Contenido |
|---|---|---|
| `attempts/NNNN.intent.json` | **antes** de llamar al motor, ya persistido en disco | plan, huella del plan, paso, tarea, huella de la tarea, operación, `run_id`, solicitud y aprobación |
| `attempts/NNNN.json` | después | lo anterior más el resultado (`status`, `execution_status`, `verification_status`, códigos de error, `next_action`, `reason`) |

- El `run_id` se genera antes del despacho y se pasa al motor, así que la evidencia de la ejecución
  (que el motor escribe durante la propia ejecución) lleva el mismo identificador que la intención.
- Si la intención no se puede persistir, **no se despacha nada** (`record_failed`, `submitted: false`).
- Si el resultado no se puede persistir, se informa (`record_failed`, `submitted: true`, revisión).
- Una intención sin resultado es un intento de **resultado desconocido** (`outcome_unknown`): la
  tarea pudo ejecutarse o no. El paso **nunca se vuelve a despachar**, sea cual sea su operación.
- Recuperación:
  - **Por verificación:** si el paso es una escritura y hay un paso `VERIFY` que depende de él y
    cubre sus recursos, ese `VERIFY` puede ejecutarse. Si verifica (`VERIFIED`), la escritura cuenta
    como hecha; si no, el plan se detiene para revisión.
  - **Por revisión humana:** en cualquier otro caso. La persona revisa la evidencia (`show-evidence`
    con el `run_id` de la intención) y, si hace falta repetir el trabajo, lo hace con un plan nuevo,
    una tarea distinta (otro `task_id`, porque solicitudes y aprobaciones se ligan a la huella de la
    tarea) y una aprobación nueva. La CLI no ofrece forma de marcar un intento como «no ejecutado».
- Un intento cuenta como despachado salvo que el motor lo haya rechazado limpiamente: cualquier
  resultado `REQUIRES_REVIEW` o con `INTERNAL_ERROR`/`EVIDENCE_ERROR` cuenta, aunque diga
  `NOT_EXECUTED` (un fallo del motor tras volver el adaptador puede decirlo). Una escritura en
  cualquiera de esos estados, o en `outcome_unknown`, solo puede comprobarla un `VERIFY` que la cubra.
- Las intenciones cuentan para `max_steps`. Un paso con una solicitud de aprobación pendiente no se
  envía al motor ni se registra (`approval_pending`): esperar no consume `max_steps`.
- Los registros anteriores a este ADR (solo resultado, sin intención) se siguen leyendo.

**Garantía real: como máximo un despacho por paso, no ejecución exactamente una vez.** Un fallo
entre el efecto externo y el registro del resultado impide saber con certeza si la operación se
completó; por eso ese estado nunca se resuelve solo.

### 2. Cerrojo con `flock` del sistema operativo

- El cerrojo del plan es un `flock(LOCK_EX | LOCK_NB)` sobre `plans/<plan_id>/lock`. El archivo
  nunca se borra; lo que importa es el bloqueo, no su existencia.
- El sistema operativo libera el bloqueo cuando su proceso termina, se cae o se mata, y tras un
  reinicio no queda ninguno. Un cerrojo abandonado no bloquea el plan, y nunca se rompe el de un
  proceso vivo.
- No depende de PID, así que la reutilización de PID no le afecta.
- `plan-status` solo comprueba el cerrojo cuando hay un intento sin resultado, para distinguir «en
  curso» (`in_progress`) de «resultado desconocido» (`outcome_unknown`).
- Recuperar el cerrojo **no** autoriza a repetir nada: el estado de los intentos decide.

Alternativa descartada: archivo de cerrojo gestionado a mano con PID y marca de tiempo. Exige decidir
cuándo un cerrojo está abandonado (PID reutilizado, otro equipo, reloj), y un error rompe el cerrojo
de un proceso vivo. `flock` delega esa decisión en el núcleo.

### 3. Registros atómicos y validados

- Escritura: documento completo en un temporal privado (`0600`) del mismo directorio, `fsync`,
  `link(2)` al nombre final (falla si ya existe y no sigue enlaces simbólicos), `fsync` del
  directorio y borrado del temporal. Tras una caída hay un registro completo o ninguno.
- Lectura: sin seguir enlaces simbólicos, con tamaño máximo, y validando campos, tipos, valores de
  estado conocidos y coherencia con su nombre (número de intento, plan, solicitud, proyecto) y con
  el plan (paso existente, huellas). Un registro inválido produce `state_corrupt`: **nunca se
  ignora ni se reconstruye**.
- La lectura no se bloquea ante un FIFO ni acepta directorios: solo archivos regulares. JSON con
  enteros enormes o anidamiento extremo también es `state_corrupt`. Un archivo inesperado entre los
  intentos (salvo temporales `.tmp-*.part` de una escritura interrumpida) es `state_corrupt`.
- Durabilidad: tras el `link` se hace `fsync` del directorio del registro y de los dos superiores,
  que pueden acabar de crearse. Un error de E/S en ese `fsync` se informa.
- Una decisión de aprobación se vuelve a comprobar al leerla con las mismas reglas con que se
  escribió: nombre válido y distinto del solicitante (normalizado NFKC y sin distinguir
  mayúsculas), registrada mientras la solicitud estaba abierta, aprobación coherente con la
  solicitud y con su duración exacta. Es defensa en profundidad, no una frontera.
- Los nombres (`--requested-by`, `--by`) deben tener 1–128 caracteres imprimibles: sin caracteres de
  control, invisibles ni de dirección del texto. La pantalla de `decide-approval` escapa esos
  caracteres en todo lo que procede del plan o de la tarea.
- Una solicitud de aprobación guarda la huella de los límites con que se pidió; si el plan se
  ejecuta con otros, el paso se rechaza (`limits_changed`) y `request-approval` crea una solicitud
  nueva con los límites actuales (salvo que la anterior esté rechazada o usada, que es definitivo).

### 4. Errores normalizados en la CLI

Los siete comandos de orquestación responden con un documento JSON en stdout y un diagnóstico breve
en stderr, nunca con una traza:

| `reason` | Código | Cuándo |
|---|---|---|
| `state_corrupt` | 6 | registro truncado, inválido o incoherente; requiere revisión |
| `state_unavailable` | 1 | el estado no se puede leer ni escribir (permisos, E/S) |
| `outcome_unknown` | 6 | `run-step` sobre un paso con intento sin resultado |
| `record_failed` | 4 sin despacho, 6 tras despacho | no se pudo persistir la intención o el resultado |
| `internal_error` | 1 | cualquier otro fallo inesperado; el mensaje solo da el tipo de error |

`plan-status` informa de `plan_changed` y `limits_changed` en lugar de tratar los intentos de otro
plan o de otros límites como corrupción. Los demás códigos no cambian.

## Consecuencias

- Sin base de datos ni dependencias nuevas: biblioteca estándar (`fcntl`, `os.link`).
- **Plataformas:** necesita `flock` y enlaces duros (Linux y macOS en sistemas de archivos
  locales). En Windows no hay `fcntl`: la orquestación se niega a ejecutar pasos
  (`state_unavailable`) en lugar de usar un cerrojo inseguro. En sistemas de archivos de red (NFS,
  SMB) `flock` y `link` pueden no ser fiables: la raíz de evidencias debe estar en disco local.
- Un registro corrupto detiene el plan hasta que una persona lo revise; no hay reparación
  automática.
- `events.jsonl` (registro del motor, ADR-009) sigue siendo un archivo de líneas añadidas: una caída
  puede dejar la última línea incompleta. La orquestación no lo lee.
- Sistemas de archivos sin enlaces duros (vfat, exFAT, algunos FUSE o SMB): toda escritura falla y
  nada se despacha (`record_failed`).
- Un `SIGKILL` justo entre crear el temporal y borrarlo deja un `.tmp-*.part` huérfano; nunca se lee
  como registro.
- Los comandos de consulta pueden crear directorios vacíos bajo la raíz de evidencias.
- Nada de esto convierte los registros en prueba de manipulación: el mismo usuario puede editarlos
  (SECURITY.md, fase 5).
