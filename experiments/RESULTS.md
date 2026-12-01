# Resultados de la evaluación real (1-12-2026)

Este documento resume la **primera ejecución real** del protocolo experimental en el
equipo del autor. Todo lo que hay en `incidents/`, `snapshots/`, `runs/`, `results/`,
`examples/` y `../docs/screens/` procede de esta ejecución. Lo que hay en `samples/` es
sintético y no es un resultado.

## 1. Entorno

| Elemento | Valor |
|---|---|
| Equipo | Windows 11, Intel Core Ultra 9 285H, 32 GB RAM, NVIDIA RTX 5050 Laptop (8 GB) |
| Clúster | minikube v1.39.0 (driver docker, runtime containerd), 6 CPU, 12 GB, Kubernetes v1.37, metrics-server |
| Observabilidad | ECK 2.16.1, Elasticsearch/Kibana/Filebeat 8.19.3 (1 nodo, 3 GiB, ML desactivado) |
| Carga | Locust 2.37.0 en el clúster, 20 usuarios × 1 petición/s |
| Motor RCA | Python 3.14, paquete `rca` de este repositorio, ejecutado en Windows (PowerShell) |
| LLM | Ollama 0.40.19, `qwen3:8b` (digest `500a1f067a9f…b8b41`), temperatura 0, semilla 42, `num_ctx` 10 240, `num_predict` 2 048, sin razonamiento previo (`think=false`), salida restringida por esquema JSON |
| Prompt | v1.0 (sin cambios respecto al repositorio) |

`num_ctx` se fijó en 10 240 porque el prompt más largo (E3-04, 104 eventos) ocupa
7 691 tokens: con 8 192 no cabía la respuesta. Con 10 240 Ollama carga el modelo al
92 % en GPU y 8 % en CPU (`ollama ps`).

## 2. Procedimiento seguido

1. Despliegue (`make eck build deploy-elastic setup-es deploy-app`, en PowerShell con las
   órdenes equivalentes). Prueba de humo: 20 rps, 0 % de fallos en Locust; un
   `correlation_id` se reconstruye en gateway → orders → inventory
   (`docs/screens/E1-01-kibana-correlation-id.png`).
2. Escenarios: `scenarios/run_all.ps1` (E1, E2, E3 × 5 repeticiones, en serie; ≈ 8 min
   cada una). t0 y causa real en `incidents/<id>.json`.

   | Escenario | t0 de las 5 repeticiones (UTC, 1-12-2026) | Causa real |
   |---|---|---|
   | E1 caída de pod | 16:34:31, 16:42:08, 16:49:26, 16:56:43, 17:04:00 | inventory / crash |
   | E2 latencia (2 500 ms, 180 s) | 17:11:18, 17:18:35, 17:25:53, 17:33:13, 17:40:34 | inventory / latency |
   | E3 pico de carga (120 rps, 240 s) | 17:47:52, 17:57:08, 18:06:09, 18:15:10, 18:24:10 | orders / capacity |

3. `rca snapshot --all` → `snapshots/` (27 000–60 000 documentos por incidente).
4. `rca correlate --all`, `rca baseline --all --source saved`.
5. `rca analyze --all --runs 5 --source saved` (75 análisis).
6. `rca evaluate` → `results/ollama__qwen3-8b/`.

## 3. Métricas (apartado 3.3.4)

Copiado de `results/ollama__qwen3-8b/summary.md`:

| Escenario | Top-1 comp. | Top-1 comp.+tipo | Top-3 | Fundamentadas en la causa | Esquema válido | Estables | Línea base B comp. | Línea base B comp.+tipo |
|---|---|---|---|---|---|---|---|---|
| E1 | 25/25 (100 %) | 25/25 (100 %) | 25/25 (100 %) | 25/25 (100 %) | 25/25 (100 %) | 5/5 (100 %) | 5/5 (100 %) | 5/5 (100 %) |
| E2 | 10/25 (40 %) | 10/25 (40 %) | 25/25 (100 %) | 24/25 (96 %) | 25/25 (100 %) | 5/5 (100 %) | 0/5 (0 %) | 0/5 (0 %) |
| E3 | 16/25 (64 %) | 0/25 (0 %) | 16/25 (64 %) | 16/25 (64 %) | 16/25 (64 %) | 3/5 (60 %) | 1/5 (20 %) | 0/5 (0 %) |
| Total | 51/75 (68 %) | 35/75 (47 %) | 66/75 (88 %) | 65/75 (87 %) | 66/75 (88 %) | 13/15 (87 %) | 6/15 (40 %) | 5/15 (33 %) |

| Escenario | Eventos en bruto (media) | En línea temporal (media) | Reducción | Tokens entrada | Tokens salida | Segundos por análisis |
|---|---|---|---|---|---|---|
| E1 | 27 583 | 67 | 99,8 % | 4 996 | 1 189 | 73,3 |
| E2 | 34 197 | 41 | 99,9 % | 3 442 | 776 | 65,3 |
| E3 | 56 144 | 90 | 99,8 % | 6 776 | 1 510 | 152,0 |
| Total | 39 308 | 66 | 99,8 % | 5 071 | 1 158 | 96,9 |

Estado de validación de las 75 salidas: 65 `grounded`, 1 `ungrounded`, 9 `invalid_schema`.

## 4. Observaciones (para la discusión, 4.3)

- **H5 cumplido**: la reducción supera el 90 % en los 15 incidentes (99,7–99,9 %) y el
  evento de la causa está en la línea temporal (borrado del pod en E1, `slow_request` de
  inventory en E2, `SuccessfulRescale` y `overload` de orders en E3).
- **E1**: modelo y línea base B aciertan siempre; el evento del orquestador
  (`ScalingReplicaSet`/`Killing` de inventory) aparece justo en t0.
- **E2** (el caso que la memoria predice difícil para B): B falla en 5/5 porque el
  primer síntoma registrado es el timeout de gateway. El modelo acierta en 2 de 5
  incidentes (E2-02, E2-03, siempre en las 5 repeticiones) y en los otros 3 elige
  orders (capacidad o latencia), engañado por el volumen de eventos `overload`; la causa
  real está siempre en su top-3 (100 %).
- **E3**: el modelo señala el componente correcto (orders) en todas las respuestas
  válidas, pero lo clasifica como `crash`, no `capacity`: en el clúster real orders falla
  sus sondas de *readiness* y *liveness* durante el pico (eventos `Unhealthy`, sin
  reinicios) y el modelo lo interpreta como caída. Top-1 componente+tipo = 0 %.
- **Salidas inválidas**: las 9 (E3-02 rep 2–5, E3-04 rep 1–5) se cortaron al llegar a
  `num_predict` = 2 048 tokens: el modelo enumera como evidencia todos los
  identificadores de la línea temporal (`ev-025` … `ev-104`) y repite frases en la
  explicación. Ejemplo en `examples/E3-04-rep1/`. Es una limitación del modelo de 8B
  con el prompt v1.0; no se ha corregido para no alterar la configuración evaluada.
  Mejora propuesta (v1.1): `maxItems` en `evidencias` y longitud máxima en
  `explicacion` dentro del esquema.
- **Determinismo**: con temperatura 0 y semilla fija, en los 15 incidentes la salida
  de la repetición 1 difiere en el texto y las repeticiones 2–5 son idénticas byte a
  byte (comprobado con un hash de `raw_output`). La explicación más probable es que a
  partir de la segunda llamada Ollama reutiliza la caché KV del prompt, que cambia la
  aritmética. En la mayoría de casos la diferencia no cambia el veredicto; sí en E3-02
  (rep 1 válida, rep 2–5 cortadas) y E2-04 (rep 1 `ungrounded`, resto `grounded`). En la
  práctica, la estabilidad mide dos salidas distintas por incidente, no cinco.
- **Tiempo**: 97 s de media por análisis (E3: 152 s), por encima del RNF de 60 s; el
  tiempo crece con la salida, y las salidas cortadas son las más lentas (≈ 190–240 s).
- **Línea base B** acierta 6/15 componentes; el modelo 51/75 respuestas (68 %).

## 5. Evidencias

| Ruta | Contenido |
|---|---|
| `incidents/E?-0?.json` | t0, ventana, acción inyectada y causa real |
| `snapshots/E?-0?.jsonl.gz` | documentos en bruto de ES de cada ventana |
| `runs/<id>/timeline.json`, `baseline_b.json` | línea temporal y veredicto de B |
| `runs/<id>/ollama__qwen3-8b/rep-0N-*.json` | cada análisis: prompt exacto, salida bruta, validación, tokens, tiempo |
| `results/ollama__qwen3-8b/` | `summary.md`, `runs.csv`, `incidents.csv` |
| `examples/E2-02-rep1/` | ejemplo completo de entrada y salida (acierto donde B falla) |
| `examples/E2-01-rep1/` | ejemplo de respuesta fundamentada pero errónea |
| `examples/E3-04-rep1/` | ejemplo de salida cortada (`invalid_schema`) |
| `../docs/screens/*-kibana-*.png` | Kibana Discover: errores, eventos K8s y una petición por `correlation_id` |
| `../docs/screens/*-ui*.png` | interfaz Streamlit con incidentes y análisis reales (`-researcher`: modo investigador) |

Las capturas se regeneran con `experiments/tools/kibana_screens.py` y
`experiments/tools/ui_screens.py`; los ejemplos con `experiments/tools/export_example.py`.
