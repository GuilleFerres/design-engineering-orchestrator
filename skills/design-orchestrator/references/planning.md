# Planificación

## Formato del plan

```json
{
  "contract_version": "1.0",
  "plan_id": "plan-title-update-001",
  "project_id": "demo-docs",
  "objective": "Cambiar el título de doc-intro y verificarlo.",
  "created_at": "2026-12-01T09:00:00Z",
  "steps": [
    {
      "step_id": "s1",
      "task": { "...": "tarea completa según el contrato task 1.0" },
      "depends_on": [],
      "expected_result": "El título actual de doc-intro.",
      "success_criteria": ["El paso termina en COMPLETED."],
      "requires_approval": false
    }
  ],
  "stop_conditions": ["Detenerse si el documento no existe."]
}
```

| Campo | Significado |
|---|---|
| `plan_id` | Identificador nuevo para cada plan. |
| `objective` | El objetivo de la persona, en una frase. |
| `created_at` | La hora actual, obtenida con `date -u +%Y-%m-%dT%H:%M:%SZ`. Nunca la inventes. |
| `steps[].task` | Una tarea completa y válida (operación y recursos incluidos). |
| `steps[].depends_on` | Pasos **anteriores** que deben estar completos. |
| `steps[].expected_result` | Lo que esperas obtener o cambiar. Se muestra en la solicitud de aprobación. |
| `steps[].success_criteria` | Cómo sabrás que el paso cumplió su propósito. |
| `steps[].requires_approval` | Tu expectativa. Debe coincidir con la política: `true` en `WRITE`. Si no coincide, el plan se rechaza. |
| `stop_conditions` | Condiciones de parada adicionales (orientación). Las del motor se aplican siempre. |

Ejemplos completos en `examples/orchestration/plans/` del repositorio.

## Reglas

1. Un objetivo identificado y un proyecto identificado antes de planificar.
2. Ejecución secuencial: sin paralelismo, sin subplanes, sin planes recursivos.
3. Solo operaciones y recursos que `capabilities` permite y que el objetivo necesita.
4. Cada `WRITE` lleva un `VERIFY` posterior sobre los mismos recursos que depende de él.
   Un paso que no sea `VERIFY` y dependa de una escritura no se ejecuta hasta que esté verificada.
5. Lo mínimo para el objetivo: el motor limita `max_tasks` por plan y `max_steps` intentos.
6. Un plan iniciado no se cambia: el motor lo detecta por su huella (`plan_changed`).
   Para replantear, crea un plan con otro `plan_id`.
7. No pongas en `objective`, `parameters` ni `rules` secretos, datos de clientes ni tus razonamientos.
8. Si el objetivo exige algo que la configuración no permite, no lo fuerces: informa.
