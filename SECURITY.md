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

## Notificación de vulnerabilidades

No abras una incidencia pública por una posible vulnerabilidad. Contacta en privado con los
responsables del repositorio. Se definirá un canal formal de notificación antes de la primera versión
distribuida (fase 8).
