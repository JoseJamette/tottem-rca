"""Recolector de eventos de Kubernetes (contrato C2).

Observa la API de eventos del espacio de nombres de la aplicación (eliminaciones y
reinicios de pods, cambios de réplicas, decisiones del HPA, fallos de sondas) y los
indexa en Elasticsearch, en ``k8s-events-AAAA.MM.DD``, con los mismos campos
temporales y de servicio que los logs de aplicación (4.2.3).

Marca temporal: ``lastTimestamp`` de Kubernetes tiene resolución de segundos, mientras
que los logs tienen milisegundos. Como el recolector recibe los eventos en tiempo
real por *watch*, ``@timestamp`` es el instante de recepción cuando el evento es
reciente (diferencia < ``FRESH_TOLERANCE_S``) y el instante de Kubernetes en caso
contrario. El valor original se conserva en ``k8s.timestamp``.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from datetime import UTC, datetime

from elasticsearch import Elasticsearch
from kubernetes import client, config, watch

SCHEMA_VERSION = "1"
NAMESPACE = os.getenv("WATCH_NAMESPACE", "app")
SERVICES = [s.strip() for s in os.getenv("SERVICES", "gateway,orders,inventory").split(",") if s.strip()]
INDEX_PREFIX = os.getenv("INDEX_PREFIX", "k8s-events")
FRESH_TOLERANCE_S = float(os.getenv("FRESH_TOLERANCE_S", "5"))

log = logging.getLogger("events-collector")


def service_of(object_name: str) -> str:
    """Asocia el objeto implicado (pod, replicaset, deployment, hpa) a un servicio por prefijo."""
    for service in SERVICES:
        if object_name == service or object_name.startswith(service + "-"):
            return service
    return "cluster"


def event_time(ev) -> datetime:
    for candidate in (ev.event_time, ev.last_timestamp, ev.first_timestamp, ev.metadata.creation_timestamp):
        if candidate is not None:
            return candidate.astimezone(UTC)
    return datetime.now(UTC)


def to_document(ev, observed_at: datetime) -> dict:
    k8s_ts = event_time(ev)
    fresh = abs((observed_at - k8s_ts).total_seconds()) < FRESH_TOLERANCE_S
    timestamp = observed_at if fresh else k8s_ts
    obj = ev.involved_object
    return {
        "@timestamp": timestamp.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "service.name": service_of(obj.name or ""),
        "log.level": "WARN" if ev.type == "Warning" else "INFO",
        "message": ev.message or "",
        "kind": "k8s_event",
        "k8s.reason": ev.reason,
        "k8s.type": ev.type,
        "k8s.kind": obj.kind,
        "k8s.object": obj.name,
        "k8s.namespace": obj.namespace,
        "k8s.count": ev.count or 1,
        "k8s.component": ev.source.component if ev.source else None,
        "k8s.timestamp": k8s_ts.isoformat(),
        "schema_version": SCHEMA_VERSION,
    }


def es_client() -> Elasticsearch:
    return Elasticsearch(
        os.environ["ES_URL"],
        basic_auth=(os.getenv("ES_USER", "elastic"), os.environ["ES_PASSWORD"]),
        ca_certs=os.getenv("ES_CA_CERTS") or None,
        verify_certs=os.getenv("ES_VERIFY_CERTS", "true").lower() == "true",
    )


def run() -> None:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                        format='{"collector_log": "%(levelname)s %(message)s"}')
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()
    core = client.CoreV1Api()
    es = es_client()

    # Solo eventos nuevos: el watch empieza en la versión actual del listado.
    resource_version = core.list_namespaced_event(NAMESPACE).metadata.resource_version
    log.info(f"watching namespace={NAMESPACE} from resourceVersion={resource_version}")
    while True:
        w = watch.Watch()
        try:
            for item in w.stream(core.list_namespaced_event, NAMESPACE,
                                 resource_version=resource_version, timeout_seconds=300):
                ev = item["object"]
                resource_version = ev.metadata.resource_version
                if item["type"] not in ("ADDED", "MODIFIED"):
                    continue
                doc = to_document(ev, datetime.now(UTC))
                index = f"{INDEX_PREFIX}-{doc['@timestamp'][:10].replace('-', '.')}"
                doc_id = f"{ev.metadata.uid}-{doc['k8s.count']}"
                es.index(index=index, id=doc_id, document=doc)
                log.info(json.dumps({"reason": ev.reason, "object": doc["k8s.object"]}))
        except client.ApiException as exc:
            if exc.status == 410:  # resourceVersion demasiado antigua: reiniciar desde ahora
                resource_version = core.list_namespaced_event(NAMESPACE).metadata.resource_version
            else:
                log.warning(f"api error {exc.status}; retrying")
                time.sleep(2)
        except Exception as exc:  # noqa: BLE001 - el recolector no debe morir por un fallo transitorio
            log.warning(f"watch error: {exc!r}; retrying")
            time.sleep(2)


if __name__ == "__main__":
    run()
