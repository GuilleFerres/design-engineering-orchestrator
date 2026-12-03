# ADR-004: Configuración global y específica por proyecto

- **Estado:** Aceptado
- **Fecha:** 2026-12-03

## Contexto

El orquestador se reutiliza en repositorios con distintos archivos de diseño, ejecutores,
herramientas y tolerancia al riesgo. Los datos específicos de un consumidor nunca deben estar en este
repositorio, y un proyecto no debe poder debilitar en silencio los valores de seguridad por defecto.

## Decisión

Dos capas de configuración:

1. **Valores globales por defecto** incluidos con el motor: valores seguros (denegar escrituras
   externas, denegar operaciones destructivas, exigir aprobación).
2. **Configuración por proyecto** almacenada en el repositorio consumidor y generada a partir de una
   plantilla de `design_orchestrator/templates`.

Precedencia: la configuración del proyecto prevalece sobre los valores globales en los ajustes
operativos. En los ajustes de seguridad, un proyecto puede **restringir** permisos libremente;
**ampliarlos** más allá de los valores globales debe indicarse de forma explícita en el archivo del
proyecto y sigue requiriendo una aprobación registrada en tiempo de ejecución. Las credenciales nunca
forman parte de ninguna de las dos capas; proceden de variables de entorno o de un almacén de secretos.

El formato del archivo está pendiente (TOML es el candidato principal porque `tomllib` forma parte de
la biblioteca estándar).

## Alternativas consideradas

- **Solo configuración por proyecto:** simple, pero cada proyecto tendría que volver a declarar los valores de seguridad y podría olvidarlos.
- **Solo configuración global:** no permite expresar recursos ni políticas por proyecto.
- **Solo variables de entorno:** difíciles de revisar, versionar y validar.

## Consecuencias

- Positivas: comportamiento seguro sin ninguna configuración; las configuraciones de cada proyecto se pueden revisar en su propio repositorio.
- Negativas: las reglas de precedencia deben documentarse y probarse con cuidado (de forma mínima en la fase 1 y completa en la fase 6).
- Seguimiento: formato y esquema de la configuración (fase 1).
