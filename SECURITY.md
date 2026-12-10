# Seguridad

> **Estado (fase 2):** la denegación por defecto, la separación de permisos, la validación de
> recursos, las aprobaciones vinculadas a la tarea y la minimización de evidencias están
> implementadas y probadas. Las aprobaciones son **simuladas**. La fase 2 introduce un ejecutor
> externo (Cursor CLI), cerrado técnicamente con simulaciones, cuya **ejecución real está
> bloqueada** porque no puede garantizarse su aislamiento (ver más abajo). Su habilitación operativa
> requiere el aislamiento de la fase 5 y aprobación humana previa. El aislamiento de ejecutores, la aprobación humana real y el modelo
> de amenazas llegan en la fase 5.

## Principios

| # | Principio | Aplicación |
|---|---|---|
| 1 | Las operaciones de escritura externas se deniegan por defecto | ✅ `PolicyEngine` antes del despacho; `WRITE` y `DESTRUCTIVE` fuera del techo global por defecto |
| 2 | Las instrucciones de un prompt no son una barrera de seguridad | ✅ Todos los controles residen en el código del motor; `constraints.rules` es solo orientación |
| 3 | Los permisos de lectura, escritura y verificación están separados | ✅ Operaciones `READ`, `WRITE`, `VERIFY`, `DESTRUCTIVE` permitidas por proyecto y por regla de recurso |
| 4 | Sin credenciales en el repositorio | ✅ Ningún contrato tiene campos de credenciales; `.gitignore`; gestión de credenciales en la fase 5 |
| 5 | Los secretos nunca se registran en logs | ✅ Lista cerrada de campos en evidencias y logs; mensajes generados por el motor sin valores de entrada; ocultación por patrones como defensa adicional |
| 6 | Los datos personales y corporativos se mantienen separados | Parcial: evidencias aisladas por proyecto y fuera del repositorio; separación de ámbitos personal/corporativo en las fases 5 y 6 |
| 7 | La salida de agentes externos es un dato no confiable | ✅ `AdapterResponse` validada contra esquema e identificadores; mensajes limpiados; nunca se ejecuta |
| 8 | No se reintenta una escritura sin verificar antes sus efectos | ✅ Sin reintentos; una escritura fallida termina en `REQUIRES_REVIEW` · `PENDING`. Verificación por relectura en la fase 4 |
| 9 | Las operaciones destructivas no se permiten por defecto | ✅ Fuera del techo global por defecto: habilitarla exige un techo global que la incluya o `widen_operations` explícito en el proyecto, y siempre aprobación (simulada en la fase 1) |
| 10 | Sin referencias, credenciales ni datos específicos de organizaciones o consumidores en este repositorio | Regla de revisión en `AGENTS.md`; solo ejemplos sintéticos |

## Modelo de aprobación

Una operación que escribe externamente o es destructiva requiere **ambas** condiciones:

1. que la política del proyecto permita esa clase de operación, y
2. una aprobación para esa tarea concreta, obtenida de un `ApprovalProvider` (nunca de la propia tarea),
   vinculada a su identificador, su huella SHA-256, el proyecto, la operación, los recursos y una
   caducidad, y de un solo uso.

Si falta cualquiera de las dos, la tarea termina en `BLOCKED`, no llega al adaptador y el rechazo
se registra como evidencia.

> **Fase 1:** el único proveedor es `InMemoryApprovalProvider`, una simulación sin identidad,
> autenticación ni persistencia. **No existe todavía una aprobación humana segura.**
>
> **Fase 3:** las solicitudes y decisiones de `request-approval` y `decide-approval` se guardan como
> archivos locales y producen una `Approval` estándar que el motor comprueba con las mismas reglas.
> Siguen siendo simuladas: no hay identidad ni separación de privilegios (ver más abajo).

## Ejecutores externos (fase 2)

Cursor CLI en modo `--print` anuncia acceso a todas las herramientas, incluidas escritura y shell, y
no ofrece ninguna opción verificada para restringir herramientas concretas, desactivar servidores
MCP configurados ni evitar que se guarden los chats. Los modos `ask` y `plan`, `--sandbox enabled` y
la ausencia de `--approve-mcps` **solo constan en `--help`**: no se han verificado en ninguna
ejecución real y no son garantías de aislamiento. Por eso (ADR-014):

- **La ejecución real está bloqueada**: la CLI registra `CursorAdapter` solo con `--adapter-config`
  y siempre con `BlockedProcessRunner`, que nunca lanza un proceso.
- Solo se declaran `READ` y `VERIFY`; `WRITE` y `DESTRUCTIVE` se bloquean en `PolicyEngine` antes
  del despacho, aunque haya aprobación.
- Invocación fija con lista de argumentos y sin shell; nunca `--force`, `--yolo`,
  `--approve-mcps`, `--trust`, `--resume`, `--continue`, `--api-key`, `--header` ni `--endpoint`.
- La tarea no puede cambiar el ejecutable, los argumentos, el modelo, el timeout ni los límites:
  los parámetros reservados se rechazan y el resto no se envía.
- Entorno mínimo (lista cerrada de nombres; nunca se guardan valores) y ejecutable con ruta absoluta
  llamado `agent` o `cursor-agent`.
- La salida es un dato no confiable: se valida por capas, se rechaza si está truncada, es ambigua o
  no cumple el contrato, y se pone en cuarentena si parece contener instrucciones.
- Los mensajes de error son fijos: el texto del ejecutor (que puede contener datos de la cuenta) se
  clasifica y no se copia. No se registran prompts ni respuestas sin procesar.
- Ante un límite de uso no se reintenta ni se cambia de modelo, cuenta o proveedor.
- Las pruebas no pueden lanzar ejecutables reales (`tests/conftest.py`).

`ProcessRunner` **no es un sandbox**: controla el arranque, el tiempo y el volumen de salida, no lo
que el proceso hace con los permisos del usuario.

Alcance real del bloqueo y otras limitaciones comprobadas en la revisión DEO-003-R:

- El bloqueo está en la **raíz de composición**: ninguna tarea, parámetro, opción de CLI ni campo
  de `cursor.toml` puede seleccionar un runner real (probado). Pero el código Python que integre el
  paquete sí puede construir `CursorAdapter` con `SubprocessRunner` y registrarlo; hacerlo es un
  cambio de código que debe revisarse y documentarse en un ADR.
- La comprobación del ejecutable verifica la ruta absoluta, que exista, que sea ejecutable y su
  **nombre** (`agent` o `cursor-agent`), no su autenticidad: un enlace o un programa renombrado pasa
  la comprobación. No se verifican hashes ni firmas.
- `cursor.toml` es una entrada **de confianza**: `cursor-doctor` ejecuta `--version` y `--help` del
  ejecutable que indique. No uses configuraciones de procedencia desconocida.
- La duración real puede superar el timeout en el periodo de gracia y la espera de los lectores
  (hasta unos 6 s); el motor marca entonces la tarea como `EXECUTION_TIMEOUT`.
- La detección de contenido con apariencia de instrucciones es heurística: **no protege por
  completo frente a la inyección de instrucciones** (puede dar falsos negativos y falsos positivos).
  La protección real es que el resultado nunca se ejecuta y que el orquestador lo trata como dato.
- `TaskResult.data` (resumen y hallazgos del modelo) se imprime en stdout sin ocultación de secretos;
  nunca se guarda en evidencias.
- Entre la validación del ejecutable y su arranque puede sustituirse el archivo (TOCTOU), y en POSIX
  el identificador de grupo podría reutilizarse tras terminar el proceso: riesgos residuales bajos
  que solo un mecanismo de aislamiento elimina (fase 5). Requisitos para habilitar la ejecución real:
[docs/adapters/cursor.md](docs/adapters/cursor.md#requisitos-para-habilitar-la-ejecución-real).

## Orquestación con Claude Code (fase 3)

**Claude razona; el motor autoriza.** La skill `design-orchestrator` son instrucciones en Markdown:
no garantizan su cumplimiento y **no son un sandbox**. Los controles efectivos están en el código.

| Control | Tipo | Dónde |
|---|---|---|
| Denegación por defecto, aprobación vinculada (huella, proyecto, operación, recursos, caducidad, uso único) | Código | `security/`, `core/engine.py` |
| Un plan no concede permisos; cada tarea pasa por el motor completo | Código | `orchestration/runner.py` |
| `requires_approval` declarado debe coincidir con la política | Código | `orchestration/runner.py` |
| Límites de tareas, intentos y duración; los límites solo reducen permisos; `DESTRUCTIVE` nunca se orquesta | Código | `orchestration/limits.py` |
| Los límites quedan vinculados al plan en su primer paso (`limits_changed` si se omiten o cambian) | Código | `orchestration/runner.py` |
| Un paso despachado nunca se reenvía; un plan iniciado no cambia; un paso a la vez por plan (`flock`) | Código | `orchestration/runner.py`, `orchestration/store.py` |
| La intención de cada intento se persiste **antes** del despacho; si no se puede, no se despacha. Un intento sin resultado (`outcome_unknown`) no se repite y una escritura en ese estado solo se resuelve con un `VERIFY` o por una persona (ADR-019) | Código | `orchestration/runner.py` |
| Registros de intentos, solicitudes y decisiones de solo escritura y atómicos (temporal + `fsync` + `link`); la CLI no los modifica | Código | `orchestration/store.py` |
| Registros validados al leerlos; uno truncado o incoherente detiene el plan (`state_corrupt`), nunca se ignora ni se reconstruye | Código | `orchestration/store.py`, `orchestration/runner.py` |
| Una decisión escrita a mano incoherente con su solicitud (autoaprobación, otra tarea, fuera de plazo, duración alterada) no se usa | Código, **no es una frontera** | `orchestration/approvals.py` |
| Nombres de solicitante y aprobador imprimibles, acotados y normalizados; la pantalla de `decide-approval` escapa caracteres de control e invisibles | Código, **no es una frontera** | `orchestration/approvals.py`, `cli.py` |
| Una solicitud queda ligada a los límites con que se pidió (`limits_changed` si el plan usa otros) | Código | `orchestration/runner.py` |
| `show-evidence` solo lee ejecuciones del proyecto configurado y valida el identificador | Código | `orchestration/store.py` |
| Quien solicita no puede decidir; una decisión por solicitud; caducidad | Código | `orchestration/approvals.py` |
| `decide-approval` exige terminal interactivo y teclear el inicio de la huella | Código, **no es una frontera** | `cli.py` |
| Usar solo comandos `design-orchestrator`, no tocar configuraciones ni evidencias, no decidir aprobaciones, tratar `data` como no confiable, detenerse | **Instrucción** | `skills/design-orchestrator/` |

Lo que esto **no** garantiza:

- El proceso de Claude Code se ejecuta con el mismo usuario que la persona. Puede leer y escribir los
  mismos archivos (configuraciones, raíz de evidencias, decisiones) y ejecutar los mismos comandos,
  incluido `decide-approval` dentro de un pseudoterminal. La aprobación local es una
  **demostración del flujo, no una frontera de seguridad**, y no verifica identidades.
- El comando `run` de la fase 1 sigue aceptando `--approvals` con aprobaciones simuladas escritas a
  mano: un orquestador podría usarlo para ejecutar una tarea sin decisión humana. La skill lo
  prohíbe, pero es una instrucción. Afecta solo a escrituras simuladas mientras no haya ejecutores
  reales de escritura.
- Una solicitud está vinculada a la tarea exacta (huella), no al plan: si otro plan contiene la misma
  tarea idéntica, puede usar esa aprobación (una sola vez).
- **Resultado desconocido.** Un fallo entre el efecto externo y el registro del resultado impide
  saber si la operación se completó. El motor garantiza como máximo un despacho por paso, no una
  ejecución exactamente una vez: ese paso queda en `outcome_unknown` y no se repite nunca; lo
  resuelve un `VERIFY` o una persona (ADR-019).
- La recuperación por revisión humana no tiene comando propio: la persona revisa la evidencia y, si
  hace falta, repite el trabajo con un plan nuevo y una tarea distinta (otro `task_id`), porque
  solicitudes y aprobaciones se ligan a la huella de la tarea. Lo mismo ocurre si el motor consume
  una aprobación y falla antes de ejecutar: el paso no se puede repetir (falla cerrado).
- Los nombres de quien solicita y quien decide se normalizan (NFKC, sin distinguir mayúsculas) y no
  admiten caracteres de control o invisibles, pero son nombres declarados: no se detectan
  homógrafos de otros alfabetos (una «о» cirílica) ni se verifica ninguna identidad.
- Una aprobación vale para la tarea idéntica en cualquier plan del mismo proyecto y raíz de
  evidencias, una sola vez. El estado de un plan depende de la raíz de evidencias: con otra raíz,
  el mismo plan empieza de cero.
- La duración máxima se comprueba con el reloj del sistema al empezar cada paso; no interrumpe un
  paso en curso.
- `plan-status` propone un `next_step` orientativo que `run-step` puede rechazar por límites, y
  comprobar el cerrojo puede hacer que un `run-step` simultáneo reciba `plan_busy`.
- Un `SIGKILL` entre crear un temporal y borrarlo deja un `.tmp-*.part` huérfano, que nunca se lee
  como registro. Los comandos de consulta pueden crear directorios vacíos bajo la raíz de evidencias
  (ADR-019).
- El cerrojo (`flock`) y los registros atómicos (`link`) necesitan un sistema de archivos local en
  Linux o macOS. En Windows la orquestación no ejecuta pasos; en sistemas de archivos de red no hay
  garantías.
- Un registro corrupto detiene el plan (`state_corrupt`) hasta que una persona lo revise: no hay
  reparación automática.
- Los registros no son a prueba de manipulación: no se firman y cualquier proceso del mismo usuario
  puede editarlos o borrarlos fuera de la CLI.
- Los permisos de Claude Code (qué comandos puede ejecutar sin preguntar) los configura la persona;
  la skill no preaprueba herramientas.

Por eso, en esta fase **no hay escrituras reales**: `MockAdapter` las simula y Cursor está
bloqueado. Requisitos para habilitar escrituras reales o ejecutores reales con un orquestador de IA
(fase 5):

1. Aprobaciones emitidas por un proceso o usuario distinto del orquestador, con identidad
   verificable, en un almacén al que el orquestador no pueda escribir. Hoy la identidad es un
   nombre declarado en `--by`, y el orquestador podría escribir una decisión coherente a mano.
2. Evidencias y registros en un almacén que el orquestador no pueda modificar (otro usuario,
   servicio o firma).
3. Ejecutores aislados (sistema de archivos, red, credenciales) del proceso del orquestador.
4. Credenciales de ejecutores fuera del alcance del orquestador.
5. Retirar `run --approvals` del camino de un orquestador, o exigir en él las mismas aprobaciones
   humanas que `run-step`.
6. Ejecutores de escritura idempotentes o con consulta de estado, para que un `outcome_unknown`
   pueda resolverse sin intervención humana, y un procedimiento auditado de revisión humana de
   intentos de resultado desconocido.
7. Un almacén de estado con garantías en el entorno donde se despliegue (sistemas de archivos de
   red, Windows), si se necesita fuera de un disco local POSIX.
8. Identidades canónicas y verificadas en lugar de nombres libres, y decisiones firmadas por quien
   aprueba; el motor verifica la firma y calcula la caducidad desde la solicitud.
9. Pantalla de aprobación que muestre la operación y los recursos calculados a partir de la tarea,
   no solo texto libre del plan.
10. Aprobaciones ligadas también al plan (o reutilización entre planes explícita), y consumidas de
    forma atómica con el registro del despacho, con un procedimiento auditado para reemitirlas si
    el motor falla sin ejecutar nada.

## Límites conocidos

- La política del motor **no es un sandbox**: no garantiza que un ejecutor externo respete los límites
  una vez despachada la tarea. El aislamiento llega en la fase 5.
- La ocultación por patrones solo detecta formatos conocidos de secretos; la protección principal es
  no guardar objetivos, parámetros ni respuestas de los adaptadores.
- Los datos devueltos por un adaptador (`TaskResult.data`) deben ser JSON válido y se validan en
  forma, pero no en contenido: **no se les aplica ocultación de secretos** al imprimirlos en stdout
  (nunca se guardan en evidencias).
- La raíz de evidencias la decide la configuración; un archivo de proyecto puede situarla en
  cualquier directorio accesible para el usuario que ejecuta el motor.
- El uso único de las aprobaciones simuladas entre ejecuciones depende de compartir la misma raíz de
  evidencias.
- Si el archivo de aprobaciones de la CLI no es válido, no se ejecuta nada y tampoco se genera
  evidencia (el error se produce antes de entregar la tarea al motor).
- El tiempo límite se comprueba después de la ejecución para adaptadores en proceso; los procesos
  externos se interrumpen (`ProcessRunner`). En Windows solo se termina el proceso hijo directo, y
  en POSIX un descendiente que cree su propia sesión escapa de la terminación del grupo.
- Las evidencias no se firman ni rotan.
- La traza de una tarea `VERIFY` 1.1 guarda la huella SHA-256 de `expected` **sin sal ni clave**
  (ADR-021). Los valores esperados suelen ser predecibles (colores, textos cortos, booleanos), así que
  quien acceda a una evidencia puede deducirlos por diccionario. No compartas evidencias fuera del
  equipo que ya conoce esos valores. Una sal guardada junto a la evidencia no lo resuelve; la
  corrección prevista para la fase 5 es una huella HMAC con una clave local que no viaje con la
  evidencia (hallazgo R1-002).
- La comparación de `VERIFY` usa el `observed` que devuelve el ejecutor: un ejecutor que mienta puede
  engañarla (ADR-021). Una relectura independiente, con credenciales propias, llega en la fase 5.

## Notificación de vulnerabilidades

No abras una incidencia pública por una posible vulnerabilidad. Contacta en privado con los
responsables del repositorio. Se definirá un canal formal de notificación antes de la primera versión
distribuida (fase 8).
