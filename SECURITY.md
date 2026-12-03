# Seguridad

> **Estado:** estos son principios de diseño. En la fase 0 no existe código que los aplique. La
> denegación por defecto mínima llega en la fase 1; el refuerzo, el aislamiento y el modelo de
> amenazas, en la fase 5.

## Principios

| # | Principio | Cómo se aplicará |
|---|---|---|
| 1 | Las operaciones de escritura externas se deniegan por defecto | Comprobación de política en el motor antes del despacho (fase 1) |
| 2 | Las instrucciones de un prompt no son una barrera de seguridad | Todos los controles residen en el código del motor, no en los prompts de los agentes |
| 3 | Los permisos de lectura, escritura y verificación están separados | Concesiones de permisos independientes por tarea y por paso de workflow |
| 4 | Sin credenciales en el repositorio | Reglas de `.gitignore`; credenciales solo desde variables de entorno o almacenes de secretos (fase 5) |
| 5 | Los secretos nunca se registran en logs | Ocultación en logs, evidencias y mensajes de error (mínima en la fase 1, completa en la fase 5) |
| 6 | Los datos personales y corporativos se mantienen separados | Ámbitos de configuración y ubicaciones de evidencias independientes (fases 5 y 6) |
| 7 | La salida de agentes externos es un dato no confiable | Validación con esquemas; la salida nunca se ejecuta ni se trata como instrucciones |
| 8 | No se reintenta una escritura sin verificar antes sus efectos | Paso de verificación por relectura antes de cualquier reintento (fase 4) |
| 9 | Las operaciones destructivas no se permiten por defecto | Permiso explícito en la política más aprobación humana registrada |
| 10 | Sin referencias, credenciales ni datos específicos de organizaciones o consumidores en este repositorio | Regla de revisión en `AGENTS.md`; solo ejemplos sintéticos |

## Modelo de aprobación (objetivo)

Una operación que escribe externamente o es destructiva requiere **ambas** condiciones:

1. que la política del proyecto permita esa clase de operación, y
2. una aprobación humana registrada para la tarea concreta.

Si falta cualquiera de las dos, la tarea se rechaza y el rechazo se registra como evidencia.

## Notificación de vulnerabilidades

No abras una incidencia pública por una posible vulnerabilidad. Contacta en privado con los
responsables del repositorio. Se definirá un canal formal de notificación antes de la primera versión
distribuida (fase 8).
