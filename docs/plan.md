# Plan de desarrollo del prototipo tottem-rca

Este documento es el plan de ingeniería del prototipo descrito en el capítulo 4 de la
memoria del TFM («Análisis de causa raíz de fallos en cascada en arquitecturas
cloud-native mediante correlación de eventos y modelos de lenguaje»). Traduce los
requisitos RF01–RF15 y los requisitos no funcionales del apartado 4.1 en una
arquitectura, un método de RCA, unos módulos con responsabilidades claras, unos
contratos de datos versionados y unos hitos verificables.

Convenciones del documento:

- **Diseño previsto**: lo que este plan define.
- **Implementado**: lo que existe en el repositorio (ver la columna «Estado» de la
  tabla de hitos).
- **Verificado**: lo que se ha comprobado ejecutándolo en minikube. Las cifras de
  `experiments/RESULTS.md` y `experiments/results/` proceden de la ejecución real del
  1-12-2026; las de `experiments/samples/` son sintéticas.

---

## 1. Decisiones de partida

| Decisión | Elección | Motivo (traza a la memoria) |
|---|---|---|
| Orquestador | minikube, un nodo (6 CPU, 12 GB) | Equipo personal; reloj único (4.2.4, Lamport) |
| Aplicación | 3 servicios FastAPI propios: gateway → orders → inventory | Control total de la instrumentación y de la inyección de fallos (4.2.2) |
| Logs | JSON por stdout, una línea por evento, esquema de la tabla 9 | RF03 |
| Correlación | Cabecera `X-Correlation-ID` (extremo a extremo) y `X-Request-ID` (por llamada) | RF02 |
| Recolección | Filebeat DaemonSet gestionado por ECK, sin Logstash | RNF memoria; riesgo 1 de la tabla 7 |
| Eventos K8s | Recolector propio en Python → índice `k8s-events` | Los eventos del orquestador no están en los logs (4.2.3) |
| Almacén | Elasticsearch 8.x, un nodo, sin réplicas, retención 7 días | RNF de recursos |
| Carga | Locust en el clúster, ritmo constante por usuario | Mismo lenguaje (Python); permite cambiar la carga en E3 |
| Motor RCA | Paquete Python `rca`, fuera del clúster | Separación prototipo/aplicación (4.2.1) |
| LLM | Interfaz `LLMProvider`; por defecto **Ollama local** (`qwen3:8b`), además de servidor compatible con OpenAI y, opcionalmente, Anthropic | Coste cero: el autor no usará API de pago (decisión del 1-12-2026) |
| Interfaz | Streamlit | RF12; mínimo esfuerzo de UI |
| Pruebas | pytest con ficheros de eventos sintéticos y respuestas grabadas | Plan de pruebas 4.2.8 |

### 1.1 Cambio respecto a la memoria: modelo local y sin coste

La memoria (3.3.3, tabla 6, 4.1.4 y 4.2.5) elige Claude Sonnet 5.5 por API y descarta
los modelos locales. El autor ha decidido no usar ninguna API de pago, así que el
prototipo invierte esa decisión:

- El módulo LLM depende de una interfaz (`LLMProvider`) y el proveedor se elige en
  `.env` (`LLM_PROVIDER`).
- **Por defecto se usa Ollama en local** con `qwen3:8b` (unos 5 GB cuantizado a 4
  bits), que cabe en la GPU del equipo del autor; `qwen3:4b` queda como alternativa.
- Se mantiene la opción de un servidor compatible con OpenAI (llama.cpp, LM Studio) y
  la de Anthropic, que no se usará en la evaluación.

Consecuencias técnicas:

1. **Coste y privacidad**: coste nulo y los datos no salen del equipo.
2. **Salida estructurada**: Ollama restringe la decodificación con el esquema JSON
   (parámetro `format`), pero su fiabilidad depende del modelo. El validador comprueba
   siempre el esquema y la métrica «validez de esquema» pasa a ser relevante.
3. **Determinismo**: en local sí se fijan `temperature = 0` y una semilla, lo que
   debería mejorar la estabilidad entre repeticiones. Se sigue midiendo (RF13).
4. **Recursos**: el equipo del autor (Windows 11 con WSL2, Intel Core Ultra 9 285H de
   16 núcleos, 32 GB de RAM y NVIDIA RTX 5050 Laptop de 8 GB) admite a la vez minikube
   (6 CPU, 12 GB) y el modelo en la GPU. Analizar sobre instantáneas con minikube
   parado queda como opción para equipos con menos memoria; el RNF de 16 GB de la
   memoria se mantiene como requisito mínimo del entorno del clúster.
5. **Tiempo**: con el modelo en GPU se espera cumplir el RNF de 60 s por análisis; se
   medirá en cada ejecución (`usage.duration_s`). Con `num_ctx = 16384` el modelo y su
   caché ocupan cerca de los 8 GB de VRAM; si Ollama descarga capas a la CPU (se ve con
   `ollama ps`), bajar `OLLAMA_NUM_CTX` a 8192, suficiente para 150 eventos.
6. **Razonamiento previo**: `OLLAMA_THINK=false` por defecto. Con GPU es viable
   activarlo; puede compararse como variante (I8).
7. **Capacidad del modelo**: un modelo de 8B es mucho menos capaz que uno comercial.
   Esto aumenta la probabilidad de respuestas no fundamentadas y hace más interesante
   la comparación con la línea base B. Es una limitación que hay que declarar.

### 1.2 Cambios de texto pendientes en la memoria

| Apartado | Cambio |
|---|---|
| 3.3.3, tabla 6 (fila LLM) | Opción: modelo local con Ollama (`qwen3:8b`, cuantizado). Alternativas: Claude Sonnet 5.5 por API, llama.cpp. Justificación: coste nulo, sin dependencia externa, datos locales, salida restringida por esquema JSON, versión del modelo fija (etiqueta y *digest* de Ollama) |
| 3.3.3, párrafo tras la tabla 6 | Sustituir «se elige un modelo comercial accesible por API…» por la justificación anterior; los inconvenientes pasan a ser la menor capacidad del modelo y el tiempo de inferencia en CPU |
| 4.1.3 RNF | «Envío exclusivo de datos sintéticos al servicio externo» deja de aplicar. «Un portátil sin GPU» → el equipo dispone de GPU para el modelo local (el clúster sigue limitado a 12 GB) |
| 4.1.4, último párrafo de tecnologías | El modelo se ejecuta en local con Ollama, con decodificación restringida por esquema JSON |
| 4.2.1 y figura 5 | El prototipo ya no se comunica con un servicio externo: el LLM corre en el equipo |
| 4.2.5 | «La temperatura se fija en el valor más bajo admitido» → temperatura 0 y semilla fija; el identificador del modelo es la etiqueta y el *digest* de Ollama |
| 4.2.8 | «Se sustituye el servicio externo por respuestas grabadas» → «se sustituye el modelo por respuestas grabadas» |
| 4.3.5, cuarta limitación | Ya no hay dependencia de un servicio externo; la limitación pasa a ser la capacidad del modelo local y los recursos del equipo |
| Referencias | Sustituir o complementar «Anthropic (2026) Structured outputs» por la documentación de Ollama sobre salidas estructuradas y la ficha del modelo Qwen3 (verificar URL y año antes de citar) |

---

## 2. Arquitectura

```
                       ┌──────────────── minikube ────────────────────────────────┐
                       │ namespace app                                            │
  Locust (20→120 rps) ─┼─► gateway (A) ──HTTP──► orders (B) ──HTTP──► inventory (C)│
                       │      │  X-Correlation-ID    │ HPA 1–3 (CPU)    │         │
                       │      └──── stdout JSON ─────┴──────────────────┘         │
                       │                                                          │
                       │ namespace elastic (operador ECK)                         │
                       │   Filebeat DaemonSet ─► Elasticsearch ◄── k8s-events-    │
                       │   (/var/log/containers)   (1 nodo)       collector       │
                       │                              ▲            (watch Events) │
                       │                           Kibana                         │
                       └──────────────────────────────┼───────────────────────────┘
                                                      │ REST (port-forward 9200)
   Equipo del investigador                            │
   ┌──────────────────────────────────────────────────┴────────────────────────┐
   │ scenarios/  → registra incidente (t0, causa real) en experiments/incidents │
   │ rca/        → extracción → normalización → filtrado → agregación →         │
   │               línea temporal → {línea base B | LLM} → validación → runs    │
   │ ui/         → Streamlit: incidentes, línea temporal, hipótesis, evidencias │
   │ LLM: Ollama local (defecto) | servidor OpenAI-compatible | Anthropic (opc.) │
   └────────────────────────────────────────────────────────────────────────────┘
```

Principios:

- **El prototipo solo ve telemetría almacenada.** `rca/` no importa nada de
  `services/`; el único acoplamiento es el esquema de logs (contrato C1).
- **La causa real nunca entra en el prompt.** El registro de incidentes (C3) se usa
  solo para fijar la ventana y para evaluar.
- **Todo análisis es reproducible sin el clúster.** La extracción puede guardarse en
  una instantánea (`experiments/snapshots/`) y repetirse el análisis sobre ella.

---

## 3. Método de RCA

### 3.1 Modelo conceptual

Se adoptan las definiciones de la sección 2.4 de la memoria: un **fallo** en un
componente produce un **error** que se manifiesta como **síntomas** observables
(eventos) en ese componente y, por propagación a través de las dependencias, en los
componentes que lo invocan. La **causa raíz** es el par *(componente, tipo de fallo)*
del fallo inicial. El vocabulario de tipos es cerrado: `crash`, `latency`,
`capacity`, `other`.

Las dependencias son una cadena A → B → C. En una cadena, un fallo en C produce
síntomas en B y A, pero no al revés. El razonamiento esperado combina tres pistas:

1. **Precedencia temporal**: el síntoma de la causa suele aparecer primero, pero no
   siempre se *registra* primero (E2: el timeout de B a los 2 s se escribe antes que
   la petición lenta de C, que termina a los 2,5 s).
2. **Dirección de la dependencia**: un error de B al invocar a C (`upstream =
   inventory`) apunta a C, no a B.
3. **Naturaleza del evento**: un evento del orquestador (eliminación de pod, escalado
   del HPA) puede ser causa (E1) o reacción (E3).

### 3.2 Canal de correlación (seis etapas, figura 6)

| Etapa | Módulo | Entrada → salida | Parámetros (por defecto) |
|---|---|---|---|
| 1. Selección | `rca.incidents` | incidente → ventana `[t0−2 min, t0+5 min]` | `WINDOW_BEFORE_S=120`, `WINDOW_AFTER_S=300` (E3: 360) |
| 2. Extracción | `rca.extract` | ES (`logs-app-*`, `k8s-events-*`) → documentos en bruto | paginación con PIT + `search_after`, lotes de 2 000 |
| 3. Normalización | `rca.normalize` | documento → `Event` | — |
| 4. Filtrado | `rca.noise` | `Event[]` → `Event[]` | descarta INFO correctos con latencia ≤ p95 del tramo previo a t0 (por servicio) |
| 5. Agregación | `rca.aggregate` | `Event[]` → `AggregatedEvent[]` | misma clave y hueco < 5 s (`BURST_GAP_S`) |
| 6. Línea temporal | `rca.timeline` | → `Timeline` con `ev-01…` | máx. 150 eventos (`MAX_TIMELINE_EVENTS`) |

**Clave de agregación**: `(servicio, origen, nivel, tipo de evento, clase de error,
upstream)`. El agrupamiento es por clave, no por adyacencia global: dos ráfagas
intercaladas de servicios distintos no se rompen entre sí.

**Recorte a 150 eventos**: si la línea temporal supera el límite, se conservan
primero todos los eventos del orquestador y los ERROR, después los WARN y por último
los INFO, y dentro de cada nivel los más tempranos. Se registra cuántos se
descartaron.

### 3.3 Línea base B (sin LLM)

Regla determinista sobre la **misma** línea temporal:

1. Considerar los eventos con `first_ts ≥ t0` (el instante de alerta; en uso real,
   el de la primera alerta).
2. Tomar el primero que sea anómalo: nivel WARN/ERROR o procedente del orquestador.
3. Componente = servicio del evento; tipo = tabla de correspondencia:

| Señal | Tipo |
|---|---|
| `connection_refused`, eventos K8s de eliminación/terminación/fallo de sonda | `crash` |
| `timeout`, `slow_request` | `latency` |
| `overload`, evento del HPA (`SuccessfulRescale`) | `capacity` |
| `http_5xx` y resto | `other` |

La línea base B está diseñada para fallar donde la memoria predice (E2, y
posiblemente E3); no debe «mejorarse» con conocimiento de los escenarios, porque es
el término de comparación.

### 3.4 Análisis con LLM

1. **Construcción del contexto** (`rca.llm.prompt`): mensaje de sistema con el rol y
   las reglas; descripción estática de la arquitectura (`rca/architecture.yaml`:
   servicios, dependencias, timeouts, reintentos, HPA); línea temporal en tabla
   compacta con tiempos relativos a t0. Sin nombre de escenario ni causa real.
2. **Generación** (`rca.llm.providers`): salida restringida al esquema JSON (C5).
3. **Validación** (`rca.llm.validator`), sin reintentos ni correcciones:
   - `invalid_schema`: no es JSON o no cumple el esquema (incluye 3 hipótesis con
     rangos 1–3 y al menos una evidencia cada una).
   - `ungrounded`: componente o tipo fuera de vocabulario, o algún identificador
     citado no existe en la línea temporal.
   - `grounded`: todo correcto.
   - `refused` / `provider_error`: el proveedor no devolvió una respuesta usable.
4. **Registro** (`rca.runs`): cada ejecución guarda la entrada exacta, la salida
   bruta, la validación, los tokens, la duración, el proveedor, el modelo y el hash
   del prompt (C6).
5. **Repeticiones** (RF13): `rca analyze --runs N` repite el análisis con la misma
   entrada.

### 3.5 Evaluación (RF14, apartado 3.3.4)

`rca evaluate` calcula, por escenario y en total, sin correcciones manuales:

| Métrica | Definición operativa |
|---|---|
| Top-1 componente | componente de la hipótesis rango 1 = componente real |
| Top-1 componente+tipo | ídem y tipo de fallo igual |
| Top-3 | la causa real (componente+tipo) aparece en alguna de las 3 hipótesis |
| Estabilidad | las N repeticiones de un incidente coinciden en (componente, tipo) del rango 1 |
| Fundamentación | estado `grounded` **y** al menos una evidencia de la hipótesis 1 es un evento del componente real (o un evento K8s sobre él) |
| Validez de esquema | proporción de salidas que no son `invalid_schema` |
| Coste | eventos en bruto, eventos en línea temporal, reducción %, tokens entrada/salida, segundos |
| Línea base B | top-1 componente y componente+tipo con la misma línea temporal |

Las salidas fallidas (`invalid_schema`, `refused`, `provider_error`) cuentan como
fallo en las métricas de acierto. Los resultados se dan como recuentos y
proporciones; no hay contrastes estadísticos.

---

## 4. Módulos y responsabilidades

```
services/
  common/tottem_common/   logging JSON, middleware de correlación, cliente con reintentos, inyección de fallos
  gateway/ orders/ inventory/   una app FastAPI cada uno
  events-collector/       watch de la API de Events → Elasticsearch
  Dockerfile              imagen única parametrizada por SERVICE
k8s/
  app/                    Deployments, Services, HPA de orders, Locust
  elastic/                ECK: Elasticsearch, Kibana, Beat (Filebeat) y RBAC
  kustomization.yaml      despliegue con un comando (RF01)
load/locustfile.py        usuario con ritmo constante (1 petición/s por usuario)
scenarios/                runner E1/E2/E3 + definición YAML; registra incidentes (RF05, RF06)
rca/                      paquete del motor (RF07–RF11, RF13, RF14) + CLI + tests
ui/app.py                 Streamlit (RF12)
experiments/              incidentes, instantáneas, ejecuciones, resultados y muestras
docs/                     este plan y los contratos de datos
```

Dependencias permitidas entre módulos del motor (sin ciclos):

```
config ← models ← normalize ← noise ← aggregate ← timeline ← pipeline
                                             ↖ baseline ↙
llm.schema ← llm.prompt ← llm.analyzer → llm.providers.*  → llm.validator
runs ← analyzer, baseline      evaluate ← runs, incidents
```

Cada etapa es una función pura sobre listas de modelos Pydantic, de modo que se
prueba sin Elasticsearch ni LLM (RNF de la memoria) y se puede citar en la memoria
como fragmento autocontenido.

---

## 5. Contratos de datos

Los contratos se detallan con ejemplos en [`docs/contratos-de-datos.md`](contratos-de-datos.md).
Resumen:

| ID | Contrato | Productor → consumidor | Definición |
|---|---|---|---|
| C1 | Log de aplicación (tabla 9) | servicios → Filebeat → ES | `services/common/tottem_common/logging.py` |
| C2 | Evento de Kubernetes | events-collector → ES | `services/events-collector/collector.py` |
| C3 | Registro de incidente (causa real, t0, ventana) | scenarios → rca, evaluate | `rca/rca/models.py::Incident` |
| C4 | Evento normalizado / agregado / línea temporal | rca interno, UI | `rca/rca/models.py` |
| C5 | Esquema de salida del LLM | LLM → validador | `rca/rca/llm/schema.py` |
| C6 | Registro de ejecución de análisis | rca → evaluate, UI | `rca/rca/models.py::AnalysisRun` |

Cada contrato lleva un campo `schema_version`. Un cambio incompatible incrementa la
versión; el prompt tiene además su propia versión (`PROMPT_VERSION`), que se congela
en el hito H6.

---

## 6. Configuración y secretos

- Toda la configuración del motor se lee de variables de entorno o de `.env`
  (`rca/rca/config.py`, pydantic-settings). `.env.example` documenta cada variable.
- `.env` está en `.gitignore`. Las credenciales (contraseña de Elasticsearch y, si se
  usara, la API key de Anthropic) no se escriben nunca en ficheros versionados ni en
  los registros de ejecución.
- Selección del LLM:

| `LLM_PROVIDER` | Variables | Uso |
|---|---|---|
| `ollama` (defecto) | `OLLAMA_BASE_URL`, `OLLAMA_MODEL=qwen3:8b`, `OLLAMA_NUM_CTX`, `OLLAMA_NUM_PREDICT`, `OLLAMA_THINK` | Evaluación principal, coste cero |
| `openai_compat` | `OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_MODEL`, `OPENAI_COMPAT_API_KEY` (opcional) | llama.cpp server, LM Studio, vLLM |
| `anthropic` | `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL=claude-sonnet-5-5`, `ANTHROPIC_EFFORT` | Opcional, de pago; no se usa en la evaluación |
| `replay` | `REPLAY_FILE` | Pruebas y demostraciones sin modelo |

---

## 7. Hitos

Las iteraciones son las de la tabla 10 de la memoria. Esta fase (construcción del
código) cubre la parte de implementación de I2–I6; las comprobaciones en minikube y
la evaluación (I7) se hacen después, en el equipo del autor.

| Hito | Entregable en el repositorio | Criterio de aceptación (memoria) | Estado |
|---|---|---|---|
| H2 | `services/`, `Dockerfile`, `k8s/app`, `load/` | Despliegue con un comando; 0 % de errores a 20 rps durante 10 min | Verificado (1-12-2026): 20 rps, 0 % de fallos |
| H3 | `k8s/elastic`, `events-collector`, plantillas de índice (`rca setup-es`) | Una petición se reconstruye por `correlation_id` en los tres servicios | Verificado (captura `docs/screens/E1-01-kibana-correlation-id.png`) |
| H4 | `scenarios/` + registro de incidentes | 5 ejecuciones por escenario con los síntomas esperados | Verificado: 15 incidentes en `experiments/incidents/` |
| H5 | `rca` etapas 1–6, línea base B, tests | La línea temporal contiene el evento de la causa y reduce el volumen > 90 % | Verificado: reducción 99,7–99,9 % |
| H6 | `rca.llm`, prompt v1.0, `ui/` | 100 % de salidas válidas respecto al esquema en las pruebas | Probado con `qwen3:8b`: 66/75 válidas (88 %); no se alcanza el 100 % (ver `experiments/RESULTS.md`) |
| H7 | `rca evaluate`, `experiments/results/` | Métricas calculadas; ≥ 5 participantes SUS | Métricas calculadas (`experiments/results/`); SUS pendiente |

### 7.1 Procedimiento de verificación previsto (fase final)

0. En Windows, todo se ejecuta desde una terminal de WSL2 (Ubuntu) con Docker Desktop
   integrado en WSL; Ollama puede seguir instalado en Windows (ver README).
1. `make cluster` → `make build` → `make deploy-elastic` → `make deploy-app`.
2. Prueba de humo: 20 rps durante 10 min, 0 % errores (H2).
3. Buscar un `correlation_id` en Kibana y ver los tres servicios (H3).
4. `make scenario S=E1 RUN=1` … para cada escenario; revisar síntomas (H4).
5. `rca snapshot` de cada incidente; `rca correlate` y comprobar reducción > 90 % y
   presencia del evento causa (H5).
6. `ollama pull qwen3:8b` y `rca analyze --all --runs 3 --source saved` (H6).
7. `rca evaluate` (H7) y sesiones de usabilidad con `ui/`.

---

## 8. Riesgos técnicos específicos de la implementación

| Riesgo | Mitigación en el código |
|---|---|
| La inyección de fallos se filtra al LLM vía logs | El endpoint `/admin/fault` no emite logs de aplicación y su acceso no se registra |
| Cambiar variables de entorno reinicia pods y contamina E2 | La latencia se inyecta en caliente por HTTP, sin reiniciar |
| Desfase entre el reloj del runner y el del clúster | t0 se toma con el reloj del equipo y minikube comparte reloj con el host; se registra también el instante de la respuesta de `kubectl` |
| Ráfagas enormes desbordan el contexto | Agregación + recorte a 150 eventos + límite de tokens comprobado antes de enviar |
| El modelo local no respeta el esquema | Validación estricta y métrica de validez de esquema; sin reintentos |
| El modelo no cabe en la VRAM y se ejecuta en parte en CPU | Comprobar con `ollama ps`; reducir `OLLAMA_NUM_CTX` o usar `qwen3:4b`; en último caso, analizar con minikube parado |
| Rechazo del proveedor (refusal) | Se registra como `refused`; no se cambia de modelo en silencio (el identificador debe ser fijo) |
