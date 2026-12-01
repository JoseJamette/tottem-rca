# Experimentos

| Carpeta | Contenido | Escrito por |
|---|---|---|
| `incidents/` | Un JSON por incidente real (E1-01 … E3-05) con t0, ventana y causa real (contrato C3) | `scenarios/run_scenario.py` |
| `snapshots/` | Documentos en bruto de la ventana de cada incidente, para repetir el análisis sin clúster | `rca snapshot` |
| `runs/` | Línea temporal, línea base B y cada ejecución del LLM con su entrada y salida exactas (C4, C6) | `rca correlate`, `rca baseline`, `rca analyze` |
| `results/` | Métricas por proveedor y modelo (`summary.md`, `runs.csv`, `incidents.csv`) | `rca evaluate` |
| `examples/` | Ejemplos reales completos de entrada y salida del LLM (prompt, esquema, petición, salida, validación) | `tools/export_example.py` |
| `tools/` | Scripts de capturas de Kibana y Streamlit y de exportación de ejemplos | — |
| `RESULTS.md` | Resumen de la evaluación real del 1-12-2026 | — |
| `samples/` | Datos **sintéticos** de ejemplo; no son resultados | `rca synth` |

Todo se versiona en Git para que la evaluación sea auditable y repetible.
