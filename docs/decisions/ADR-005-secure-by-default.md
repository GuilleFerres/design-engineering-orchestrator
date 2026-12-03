# ADR-005: Seguridad, aprobación y aislamiento por defecto

- **Estado:** Aceptado
- **Fecha:** 2026-12-03

## Contexto

Los ejecutores actúan sobre sistemas externos (primero Figma) en nombre de una persona, guiados por
modelos de IA que pueden equivocarse o ser manipulados mediante contenido inyectado. Las
instrucciones de un prompt no pueden garantizar un comportamiento seguro.

## Decisión

El motor es **seguro por defecto**, con controles aplicados en código:

- Las escrituras externas y las operaciones destructivas se deniegan salvo que la política del
  proyecto permita esa clase de operación **y** exista una aprobación humana registrada para la tarea.
- Lectura, escritura y verificación son permisos separados.
- La salida de ejecutores y herramientas es un dato no confiable: se valida con esquemas y nunca se
  ejecuta ni se sigue como instrucciones.
- Una escritura nunca se reintenta sin verificar antes sus efectos.
- Sin credenciales en el repositorio; los secretos se ocultan en logs, evidencias y errores.
- Los datos personales y corporativos se mantienen en ámbitos de configuración y ubicaciones de evidencias separados.
- Los ejecutores se ejecutan aislados y con el mínimo privilegio (mecanismo que se decidirá en la fase 5).
- Cada decisión de autorización y cada intento se registran como evidencia.

## Alternativas consideradas

- **Confiar en el criterio del orquestador y en las reglas del prompt:** sin fricción, pero no es un
  control; una sola instrucción inyectada podría provocar una escritura no aprobada.
- **Permitir por defecto con un log de auditoría:** solo detecta los problemas después de dañar archivos externos.
- **Sandbox completo desde la fase 1:** lo más robusto, pero bloquea el avance antes de conocer el modelo de ejecución; se pospone a la fase 5.

## Consecuencias

- Positivas: modo de fallo seguro; decisiones auditables; comportamiento coherente entre proyectos.
- Negativas: fricción de aprobación en los workflows de escritura; trabajo de diseño adicional para la ocultación de secretos y el aislamiento.
- Seguimiento: modelo de amenazas y mecanismo de aislamiento (fase 5).
