# Muestras (datos sintéticos)

> **Nada de esta carpeta es un resultado experimental.** Los incidentes `SYN-*` los genera
> `rca.synthetic` para probar el motor y la interfaz sin clúster. Los resultados de la
> evaluación se obtendrán solo de incidentes reales (`experiments/incidents/E*-NN.json`)
> provocados en minikube con `scenarios/run_scenario.py`.

| Ruta | Contenido |
|---|---|
| `incidents/SYN-E{1,2,3}.json` | Registro de incidente sintético (contrato C3) con su causa real |
| `snapshots/SYN-*.jsonl.gz` | Documentos en bruto con la forma de Elasticsearch (5 peticiones/s) |
| `runs/SYN-*/timeline.json` | Línea temporal resultante del canal de correlación (contrato C4) |
| `runs/SYN-*/baseline_b.json` | Resultado de la línea base B |
| `runs/SYN-E2/replay__replay/` | Ejecución con el proveedor `replay` usando la respuesta de ejemplo |
| `llm/SYN-E2.request.txt` | Petición exacta que recibiría el LLM: instrucciones, arquitectura, línea temporal y esquema |
| `llm/output-schema.json` | Esquema JSON de la respuesta (contrato C5) |
| `llm/SYN-E2.example-response.json` | **Respuesta de ejemplo escrita a mano** para ilustrar el formato. No la ha producido ningún modelo |
| `local-smoke-orders.log.jsonl` | Logs reales del servicio orders en una prueba local sin Kubernetes (una compra correcta y una con 2,5 s de latencia inyectada en inventory) |

Regenerar:

```bash
export EXPERIMENTS_DIR=experiments/samples
rca synth E1 E2 E3
rca correlate --all && rca baseline --all --source saved
rca prompt SYN-E2 --source saved --schema > experiments/samples/llm/SYN-E2.request.txt
REPLAY_FILE=experiments/samples/llm/SYN-E2.example-response.json rca analyze SYN-E2 --source saved --runs 1 --provider replay
```

Cuando existan ejecuciones reales con Anthropic o con un modelo local, el ejemplo de
entrada → salida para la memoria (4.2.5) se tomará de `experiments/runs/`, no de aquí.
