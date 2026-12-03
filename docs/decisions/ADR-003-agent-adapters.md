# ADR-003: Arquitectura basada en adaptadores de agentes

- **Estado:** Aceptado
- **Fecha:** 2026-12-03

## Contexto

Cursor CLI es el primer ejecutor, pero se esperan otros. Los ejecutores difieren en la forma de
invocarlos, el formato de salida y las capacidades, y su salida puede estar malformada o contener
instrucciones inyectadas.

## Decisión

Cada ejecutor se integra mediante un **adaptador** que implementa una única interfaz definida por el motor:

- Entrada: un contrato de tarea validado (JSON).
- Salida: un contrato de resultado (JSON) construido a partir de la salida en bruto del ejecutor, que
  se trata como **dato no confiable** y se valida antes de que el motor lo utilice.
- Los adaptadores declaran sus capacidades (por ejemplo, lectura, escritura o verificación, y las
  herramientas que soportan) para que el motor pueda asignar tareas y aplicar la política.
- Los adaptadores se registran; `core` nunca importa un adaptador concreto.
- Todos los adaptadores deben superar un conjunto compartido de pruebas de contrato.

## Alternativas consideradas

- **Programar Cursor CLI directamente en el core:** lo más rápido para la fase 2, pero cada nuevo ejecutor modificaría el core.
- **Descubrimiento de plugins mediante entry points desde el principio:** flexible, pero prematuro
  antes de que exista un solo adaptador; se puede añadir en las fases 6 u 8 sin cambiar la interfaz.

## Consecuencias

- Positivas: los ejecutores son intercambiables; el límite de confianza está en un único lugar por
  ejecutor; las pruebas con simulaciones resultan naturales.
- Negativas: la interfaz debe diseñarse de forma genérica en la fase 1, antes de tener experiencia
  con un ejecutor real; probablemente necesite una revisión versionada tras la fase 2.
