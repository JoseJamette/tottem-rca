# Orquestación del prototipo tottem-rca. Ejecutar desde la raíz del repositorio.
ECK_VERSION     ?= 2.16.1
MINIKUBE_CPUS   ?= 6
MINIKUBE_MEMORY ?= 12g
PY              ?= python3

.PHONY: help install test lint cluster eck build deploy-elastic setup-es deploy-app \
        es-forward kibana-forward es-password es-ca scenario ui demo screens

help:  ## Lista las órdenes
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-16s %s\n", $$1, $$2}'

# --- Desarrollo local -------------------------------------------------------------
install:  ## Entorno Python del motor, la UI y las pruebas (dentro de un venv)
	$(PY) -m pip install -e "rca[ui,dev]" -r services/requirements.txt -r services/events-collector/requirements.txt

test:  ## Pruebas unitarias (sin clúster ni LLM)
	cd rca && $(PY) -m pytest -q
	cd services && $(PY) -m pytest -q tests

lint:  ## Análisis estático
	ruff check .

# --- Clúster ----------------------------------------------------------------------
cluster:  ## Crea minikube con metrics-server (necesario para el HPA)
	minikube start --cpus $(MINIKUBE_CPUS) --memory $(MINIKUBE_MEMORY) --addons metrics-server

eck:  ## Instala el operador ECK
	kubectl create -f https://download.elastic.co/downloads/eck/$(ECK_VERSION)/crds.yaml || true
	kubectl apply -f https://download.elastic.co/downloads/eck/$(ECK_VERSION)/operator.yaml
	kubectl -n elastic-system rollout status statefulset/elastic-operator --timeout=300s

build:  ## Construye las imágenes dentro del Docker de minikube
	eval $$(minikube docker-env) && \
	for s in gateway orders inventory; do \
		docker build -t tottem/$$s:dev --build-arg SERVICE=$$s services || exit 1; \
	done && \
	docker build -t tottem/events-collector:dev services/events-collector

deploy-elastic:  ## Elasticsearch, Kibana, Filebeat y recolector de eventos
	kubectl apply -f k8s/namespaces.yaml
	kubectl apply -k k8s/elastic
	kubectl -n elastic wait --for=jsonpath='{.status.health}'=green elasticsearch/tottem --timeout=600s

es-forward:  ## Expone Elasticsearch en https://localhost:9200 (dejar abierto)
	kubectl -n elastic port-forward svc/tottem-es-http 9200

kibana-forward:  ## Expone Kibana en https://localhost:5601 (dejar abierto)
	kubectl -n elastic port-forward svc/tottem-kb-http 5601

es-password:  ## Muestra la contraseña del usuario elastic (copiar a .env)
	@kubectl -n elastic get secret tottem-es-elastic-user -o go-template='{{.data.elastic | base64decode}}'; echo

es-ca:  ## Exporta el CA de Elasticsearch a .es-ca.crt (no se versiona)
	kubectl -n elastic get secret tottem-es-http-certs-public -o go-template='{{index .data "ca.crt" | base64decode}}' > .es-ca.crt

setup-es:  ## Plantillas de índice y retención; antes de desplegar la aplicación
	rca setup-es

deploy-app:  ## Servicios, HPA y Locust (arranca a 20 rps)
	kubectl apply -f k8s/namespaces.yaml
	kubectl -n app create configmap locustfile --from-file=load/locustfile.py --dry-run=client -o yaml | kubectl apply -f -
	kubectl apply -k k8s/app
	kubectl -n app rollout status deploy/gateway --timeout=300s
	kubectl -n app rollout status deploy/orders --timeout=300s
	kubectl -n app rollout status deploy/inventory --timeout=300s

# --- Experimentos -----------------------------------------------------------------
scenario:  ## Ejecuta un escenario: make scenario S=E2 RUN=1
	$(PY) scenarios/run_scenario.py $(S) --run $(RUN)

ui:  ## Interfaz Streamlit
	streamlit run ui/app.py

# --- Defensa ----------------------------------------------------------------------
demo:  ## Interfaz con los datos reales guardados, sin clúster ni LLM (ver docs/demo.md)
	streamlit run ui/app.py --server.headless true --browser.gatherUsageStats false --client.toolbarMode viewer

screens:  ## Regenera las capturas de docs/screens/demo (requiere el extra [docs])
	$(PY) experiments/tools/demo_screens.py
