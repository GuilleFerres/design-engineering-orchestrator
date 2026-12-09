# Seguridad

> **Estado (fase 1):** la denegación por defecto, la separación de permisos, la validación de
> recursos, las aprobaciones vinculadas a la tarea y la minimización de evidencias están
> implementadas y probadas. Las aprobaciones son **simuladas**. El aislamiento de ejecutores, la
> aprobación humana real y el modelo de amenazas llegan en la fase 5.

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
- El tiempo límite se comprueba después de la ejecución; un adaptador en proceso no puede interrumpirse.
- Las evidencias no se firman ni rotan.

## Notificación de vulnerabilidades

No abras una incidencia pública por una posible vulnerabilidad. Contacta en privado con los
responsables del repositorio. Se definirá un canal formal de notificación antes de la primera versión
distribuida (fase 8).
