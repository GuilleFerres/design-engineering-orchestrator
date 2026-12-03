# ADR-009: Evidencias y observabilidad

- **Estado:** Aceptado
- **Fecha:** 2026-12-03

## Contexto

Cada ejecución debe dejar un registro auditable, incluidas las tareas rechazadas. Las tareas pueden
contener datos sensibles (objetivos tipo prompt, parámetros, respuestas de agentes) y las evidencias
no deben almacenar datos de proyectos consumidores en el repositorio del motor.

## Decisión

**Formato mínimo.** Un documento JSON por ejecución, validado contra `evidence.schema.json`, con
una **lista cerrada de campos**: identificadores (ejecución, tarea, proyecto), huella de la tarea,
operación, adaptador, recursos, fechas, duración, historial de estados, decisión de autorización,
resultado normalizado (estados y códigos de error) y errores generados por el motor.

**Minimización.** Nunca se guardan el objetivo, los parámetros, las reglas de restricción, los
datos devueltos por el adaptador ni sus mensajes de error. Los mensajes guardados los genera el
motor y además pasan por una ocultación de secretos basada en patrones, que es solo una defensa
adicional: no garantiza detectar secretos arbitrarios.

**Ubicación y aislamiento.**

```text
<raíz>/<project_id>/runs/<run_id>.json   evidencia de cada ejecución (escritura atómica, permisos 0600)
<raíz>/<project_id>/events.jsonl         log estructurado de transiciones de estado
<raíz>/<project_id>/approvals-used/<id>  marcas de aprobaciones ya usadas (creación atómica)
```

La raíz se toma de la configuración (`evidence.root`); por defecto
`$XDG_STATE_HOME/design-orchestrator/evidence` (o `~/.local/state/...`), fuera de cualquier repositorio.
Las rutas se construyen solo con identificadores validados; los directorios se crean de uno en uno
sin seguir enlaces simbólicos y se comprueba, tras resolver la ruta, que no sale de la raíz. No se
escribe a través de enlaces simbólicos.

La raíz la elige la configuración: un archivo de proyecto puede situarla en cualquier directorio al
que tenga acceso el usuario que ejecuta el motor. Es una decisión consciente (la configuración del
proyecto es revisable en su repositorio); la protección frente a rutas manipuladas se aplica a todo
lo que hay **dentro** de la raíz.

**Errores de persistencia.**

| Momento | Comportamiento |
|---|---|
| Antes del despacho (punto de control) | La tarea **no se despacha**; termina en `FAILED` con `EVIDENCE_ERROR` |
| Después del despacho | La tarea termina en `REQUIRES_REVIEW` con `EVIDENCE_ERROR`: pudo tener efectos sin registro |
| Fallo del log JSONL | Se añade un aviso `EVIDENCE_ERROR`; el estado no cambia (la evidencia JSON es la fuente de verdad) |

## Alternativas consideradas

- **Guardar la tarea y la respuesta completas:** máxima trazabilidad, pero almacena prompts y posibles secretos.
- **Ocultar secretos solo con expresiones regulares:** insuficiente para secretos arbitrarios.
- **Base de datos (SQLite):** consultas más ricas, pero añade estado y está fuera del alcance de esta fase.

## Consecuencias

- Positivas: evidencias auditables, pequeñas y con riesgo de fuga reducido; rechazos registrados.
- Negativas: la evidencia no permite reconstruir el contenido exacto de la tarea (solo su huella);
  sin retención, rotación ni firma de evidencias (fase 5).
