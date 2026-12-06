# tottem-rca

Prototipo del TFM *Análisis de causa raíz de fallos en cascada en arquitecturas
cloud-native mediante correlación de eventos y modelos de lenguaje*.

Una aplicación de tres microservicios en Kubernetes (minikube) genera logs JSON con
identificador de correlación; Filebeat y un recolector de eventos los llevan a
Elasticsearch; tres escenarios de fallo reproducibles (caída de pod, latencia,
capacidad) dejan registrada su causa real; un motor en Python reconstruye la línea
temporal del incidente y pide a un modelo de lenguaje una hipótesis de causa raíz
con evidencias verificables. Por defecto el modelo es **local y gratuito** (Ollama,
`qwen3:8b`); también admite cualquier servidor local compatible con OpenAI y,
opcionalmente, la API de Anthropic.

- Plan de ingeniería, método de RCA e hitos: [`docs/plan.md`](docs/plan.md)
- Contratos de datos: [`docs/contratos-de-datos.md`](docs/contratos-de-datos.md)

![Interfaz con el análisis real del incidente E2-02](docs/screens/demo/E2-02-ui-top.png)

*Análisis real del incidente E2-02 (latencia inducida en inventory) con `qwen3:8b` en local.*

## Resultados en una tabla

Ejecución real del 1-12-2026: 15 incidentes (E1–E3 × 5) y 75 análisis con `qwen3:8b`.
Detalle en [`experiments/results/ollama__qwen3-8b/summary.md`](experiments/results/ollama__qwen3-8b/summary.md).

| Escenario | Causa real | Reducción de eventos | LLM top-1 componente | LLM top-3 comp.+tipo | Línea base B componente |
|---|---|---|---|---|---|
| E1 caída de pod | inventory / crash | 99,8 % | 25/25 (100 %) | 25/25 (100 %) | 5/5 (100 %) |
| E2 latencia | inventory / latency | 99,9 % | 10/25 (40 %) | 25/25 (100 %) | 0/5 (0 %) |
| E3 capacidad | orders / capacity | 99,8 % | 16/25 (64 %) | 16/25 (64 %) | 1/5 (20 %) |
| **Total** | | **99,8 %** | **51/75 (68 %)** | **66/75 (88 %)** | **6/15 (40 %)** |

## Demostración en 1 minuto (sin clúster ni GPU)

```bash
python3 -m venv .venv && . .venv/bin/activate && make install
make demo   # abre http://localhost:8501/?incidente=E2-02&rep=1&investigador=1
```

La URL admite `incidente`, `rep`, `investigador`, `solo_citadas` y `datos=muestras`, así
que cada vista de la demo es un enlace. El guion completo, el plan B y las preguntas
probables del tribunal están en [`docs/demo.md`](docs/demo.md). `make screens` regenera
las capturas de [`docs/screens/demo/`](docs/screens/demo/) de forma reproducible.

| E1-01 · caída de pod | E3-01 · capacidad (modo investigador) | E3-04 · respuesta cortada |
|---|---|---|
| ![](docs/screens/demo/E1-01-ui.png) | ![](docs/screens/demo/E3-01-ui-researcher.png) | ![](docs/screens/demo/E3-04-ui-invalid.png) |

## Estructura

| Carpeta | Contenido |
|---|---|
| `services/` | gateway (A) → orders (B) → inventory (C) en FastAPI, biblioteca común de logging/reintentos/inyección de fallos, recolector de eventos de Kubernetes |
| `k8s/` | Manifiestos: aplicación, HPA de orders, Locust, Elasticsearch/Kibana/Filebeat con ECK |
| `load/` | Escenario de Locust (1 petición/s por usuario) |
| `scenarios/` | Runner de E1, E2 y E3 y sus parámetros; registra t0 y la causa real |
| `rca/` | Motor: extracción, normalización, filtrado, agregación, línea temporal, línea base B, LLM, validación, evaluación, CLI y pruebas |
| `ui/` | Interfaz Streamlit |
| `experiments/` | Incidentes, instantáneas, ejecuciones y resultados; `samples/` contiene datos **sintéticos** de ejemplo |

## Puesta en marcha rápida (sin clúster)

```bash
python3 -m venv .venv && . .venv/bin/activate
make install
make test                                   # pruebas unitarias, sin ES ni LLM
EXPERIMENTS_DIR=experiments/samples rca correlate SYN-E2 --show
EXPERIMENTS_DIR=experiments/samples rca prompt SYN-E2 --source saved
make ui                                     # elegir «Muestras sintéticas»
```

## Elegir el modelo de lenguaje

Copie `.env.example` a `.env` (no se versiona) y elija `LLM_PROVIDER`:

| Proveedor | Coste | Configuración mínima |
|---|---|---|
| `ollama` (por defecto) | Gratis, local | Instalar [Ollama](https://ollama.com), `ollama pull qwen3:8b` |
| `openai_compat` | Gratis, local | `OPENAI_COMPAT_BASE_URL=http://localhost:8080/v1` (llama.cpp, LM Studio, vLLM) |
| `anthropic` | De pago (opcional) | `ANTHROPIC_API_KEY=…` |
| `replay` | — | `REPLAY_FILE=ruta/respuesta.json` (pruebas y demostraciones) |

`qwen3:8b` ocupa unos 5 GB y con una GPU de 8 GB se ejecuta entero en ella (compruébelo
con `ollama ps`; si aparece parte en CPU, baje `OLLAMA_NUM_CTX` a 8192). En equipos sin
GPU o con poca memoria: use `qwen3:4b`, o analice las instantáneas (`rca snapshot --all`)
con minikube parado.

También puede elegirse por orden: `rca analyze E2-01 --runs 3 --provider openai_compat`.
Cada ejecución queda en `experiments/runs/<incidente>/<proveedor>__<modelo>/`, de
modo que se pueden evaluar y comparar modelos por separado.

## Protocolo experimental (en minikube)

En Windows, ejecute estas órdenes desde WSL2 (Ubuntu) con Docker Desktop integrado en
WSL, e instale allí `minikube`, `kubectl` y `make`. Si Ollama está instalado en Windows,
desde WSL se alcanza en `http://localhost:11434` con la red de WSL en modo `mirrored`;
si no, use la IP del host (`ip route show default | awk '{print $3}'`) en `OLLAMA_BASE_URL`.

```bash
make cluster eck build
make deploy-elastic
make es-password      # → ES_PASSWORD en .env
make es-ca            # → .es-ca.crt
make es-forward       # en otra terminal
make setup-es         # plantillas e ILM, antes de que llegue tráfico
make deploy-app       # aplicación + Locust a 20 rps

make scenario S=E1 RUN=1        # … hasta RUN=5, y lo mismo con E2 y E3
rca snapshot --all              # congela los eventos de cada incidente
ollama pull qwen3:8b
rca correlate --all
rca baseline --all --source saved
rca analyze --all --runs 3 --source saved
rca evaluate                    # experiments/results/<proveedor>__<modelo>/summary.md
```

## Estado

Desplegado y evaluado en minikube el 1-12-2026: 15 incidentes reales (E1–E3 × 5) y
75 análisis con `qwen3:8b` en local. Resultados, procedimiento y observaciones en
[`experiments/RESULTS.md`](experiments/RESULTS.md); capturas reales en `docs/screens/`.

En Windows sin WSL se puede seguir el protocolo desde PowerShell: con minikube en
*runtime* containerd, construya las imágenes con Docker Desktop y cárguelas con
`minikube image load tottem/<servicio>:dev`, y ejecute las repeticiones con
`.\scenarios\run_all.ps1`.
