# Contratos de datos

Cada contrato tiene una única definición en el código (columna «Fuente») y un campo
`schema_version`. Los ejemplos de esta página son ilustrativos.

## C1 — Log de aplicación

Fuente: `services/common/tottem_common/logging.py`. Una línea JSON por evento en la
salida estándar. Corresponde a la tabla 9 de la memoria, más `kind` y
`schema_version`.

| Campo | Tipo ES | Descripción |
|---|---|---|
| `@timestamp` | date | Instante del evento (UTC, ms), generado por el servicio al terminar la operación |
| `service.name` | keyword | `gateway`, `orders`, `inventory` |
| `pod.name` | keyword | Pod emisor (API Downward) |
| `log.level` | keyword | `DEBUG`, `INFO`, `WARN`, `ERROR` |
| `message` | text | Texto legible |
| `kind` | keyword | `request` (petición entrante terminada), `upstream_call` (intento de llamada saliente), `overload` (rechazo por saturación), `lifecycle` (arranque/parada) |
| `correlation_id` | keyword | Petición de extremo a extremo (`X-Correlation-ID`) |
| `request_id` | keyword | Llamada concreta entre dos servicios (`X-Request-ID`) |
| `status_code` | integer | Código HTTP |
| `response_time_ms` | integer | Duración en ms |
| `error_type` | keyword | `timeout`, `connection_refused`, `http_5xx`, `overload`, `none` |
| `upstream` | keyword | Servicio invocado (en llamadas salientes y en fallos causados por ellas) |

Reglas de emisión: un evento por petición entrante (INFO; WARN si supera
`SLOW_REQUEST_MS`; ERROR si responde 5xx) y un evento ERROR por cada intento fallido
de llamada saliente. `/healthz` y `/admin/*` no se registran.

```json
{"@timestamp": "2026-11-20T10:02:14.880Z", "service.name": "orders", "pod.name": "orders-7d9f8c6b5-x2kqp",
 "log.level": "ERROR", "message": "Timeout calling inventory /stock/sku-003 (attempt 2/3)", "kind": "upstream_call",
 "correlation_id": "c0f3a9e2b1d4", "request_id": "r-55871a0c2e", "status_code": 504, "response_time_ms": 2003,
 "error_type": "timeout", "upstream": "inventory", "schema_version": "1"}
```

Filebeat añade `kubernetes.*` (espacio de nombres, nodo, etiquetas) y escribe en
`logs-app-AAAA.MM.DD`.

## C2 — Evento de Kubernetes

Fuente: `services/events-collector/collector.py`. Índice `k8s-events-AAAA.MM.DD`.

| Campo | Descripción |
|---|---|
| `@timestamp` | Instante de recepción por *watch* si el evento es reciente (< 5 s); si no, el de Kubernetes |
| `service.name` | Servicio deducido del objeto implicado por prefijo; `cluster` si no corresponde a ninguno |
| `log.level` | `WARN` para eventos `Warning`, `INFO` para `Normal` |
| `kind` | Siempre `k8s_event` |
| `k8s.reason`, `k8s.type`, `k8s.kind`, `k8s.object`, `k8s.count`, `k8s.component`, `k8s.timestamp` | Datos originales del evento |

```json
{"@timestamp": "2026-11-20T10:00:00.152Z", "service.name": "inventory", "log.level": "INFO",
 "message": "Scaled down replica set inventory-5b8c9d7f6 from 1 to 0", "kind": "k8s_event",
 "k8s.reason": "ScalingReplicaSet", "k8s.type": "Normal", "k8s.kind": "Deployment", "k8s.object": "inventory",
 "k8s.count": 1, "schema_version": "1"}
```

## C3 — Registro de incidente

Fuente: `rca/rca/models.py::Incident`. Fichero `experiments/incidents/<ID>.json`,
escrito por `scenarios/run_scenario.py`. Es la única fuente de la causa real y
**no se envía nunca al LLM**.

```json
{"schema_version": "1", "incident_id": "E2-01", "scenario": "E2", "name": "Latencia inducida",
 "t0": "2026-11-20T10:00:00.412Z", "window_start": "2026-11-20T09:58:00.412Z", "window_end": "2026-11-20T10:05:00.412Z",
 "ground_truth": {"component": "inventory", "fault_type": "latency"},
 "action": {"description": "inject_delay", "params": {"target": "inventory", "delay_ms": 2500, "duration_s": 180},
            "started_at": "2026-11-20T10:00:00.412Z", "ended_at": "2026-11-20T10:03:01.020Z"}, "notes": ""}
```

## C4 — Evento normalizado, evento agregado y línea temporal

Fuente: `rca/rca/models.py` (`Event`, `AggregatedEvent`, `Timeline`).

- `Event`: `event_id`, `timestamp`, `service`, `source` (`app`|`k8s`), `level`,
  `event_type`, `error_type`, `message`, `status_code`, `response_time_ms`,
  `upstream`, `correlation_id`, `pod`, `k8s_object`.
- `event_type` se deriva sin analizar texto: `request`, `slow_request`,
  `request_failed`, `upstream_error`, `upstream_ok`, `overload`, `lifecycle`,
  `k8s:<Reason>`.
- `AggregatedEvent`: `id` (`ev-NN`), `first_ts`, `last_ts`, `count`, clave de
  agregación, `status_codes`, `latency_min/avg/max_ms`, `message` representativo,
  `pods`, `k8s_objects`, `sample_correlation_ids`.
- `Timeline`: `incident_id`, `t0`, ventana, `events`, `stats` (en bruto, tras
  filtrar, agregados, en línea temporal, recortados) y `params` (incluye los
  umbrales de latencia calculados).

Ejemplo completo: `experiments/samples/runs/SYN-E2/timeline.json`.

## C5 — Respuesta del LLM

Fuente: `rca/rca/llm/schema.py`. Esquema completo en
`experiments/samples/llm/output-schema.json`.

```json
{"hipotesis": [{"rango": 1, "componente": "inventory", "tipo_fallo": "latency",
                "descripcion": "…", "evidencias": ["ev-35", "ev-34"]}, … 3 en total],
 "explicacion": "texto breve en español",
 "sintomas_secundarios": ["ev-33", "ev-36"],
 "confianza": "alta | media | baja"}
```

Vocabularios cerrados: `componente` ∈ servicios de `architecture.yaml`;
`tipo_fallo` ∈ {`crash`, `latency`, `capacity`, `other`}.

## C6 — Registro de ejecución

Fuente: `rca/rca/models.py::AnalysisRun`. Fichero
`experiments/runs/<ID>/<proveedor>__<modelo>/rep-NN-<run_id>.json`.

Contiene: proveedor, modelo pedido y modelo servido, parámetros de generación,
versión y SHA-256 del prompt, instrucciones de sistema y mensaje exactos, esquema,
salida bruta, motivo de parada, salida parseada, validación (`grounded`,
`ungrounded`, `invalid_schema`, `refused`, `provider_error`, con incidencias e
identificadores citados o inexistentes), tokens, duración y estadísticas de la línea
temporal. No contiene credenciales.
