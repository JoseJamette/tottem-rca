"""Plantillas de índice y política de retención (4.2.3).

Fija el tipo de cada campo (keyword, entero o fecha) para que las consultas por
servicio, intervalo y clase de error sean exactas, y borra los índices a los siete
días. Se ejecuta una vez con ``rca setup-es`` antes de generar tráfico.
"""

from __future__ import annotations

from .config import Settings
from .extract import es_client

ILM_POLICY = "tottem-7d"

APP_MAPPINGS = {
    "dynamic": True,
    "properties": {
        "@timestamp": {"type": "date"},
        "service": {"properties": {"name": {"type": "keyword"}}},
        "pod": {"properties": {"name": {"type": "keyword"}}},
        "log": {"properties": {"level": {"type": "keyword"}}},
        "message": {"type": "text"},
        "kind": {"type": "keyword"},
        "correlation_id": {"type": "keyword"},
        "request_id": {"type": "keyword"},
        "status_code": {"type": "integer"},
        "response_time_ms": {"type": "integer"},
        "error_type": {"type": "keyword"},
        "upstream": {"type": "keyword"},
        "schema_version": {"type": "keyword"},
    },
}

K8S_MAPPINGS = {
    "dynamic": True,
    "properties": {
        "@timestamp": {"type": "date"},
        "service": {"properties": {"name": {"type": "keyword"}}},
        "log": {"properties": {"level": {"type": "keyword"}}},
        "message": {"type": "text"},
        "kind": {"type": "keyword"},
        "k8s": {"properties": {
            "reason": {"type": "keyword"}, "type": {"type": "keyword"}, "kind": {"type": "keyword"},
            "object": {"type": "keyword"}, "namespace": {"type": "keyword"}, "count": {"type": "integer"},
            "component": {"type": "keyword"}, "timestamp": {"type": "date"},
        }},
        "schema_version": {"type": "keyword"},
    },
}


def setup(settings: Settings) -> list[str]:
    es = es_client(settings)
    es.ilm.put_lifecycle(name=ILM_POLICY, policy={"phases": {
        "hot": {"actions": {}},
        "delete": {"min_age": "7d", "actions": {"delete": {}}},
    }})
    index_settings = {"number_of_shards": 1, "number_of_replicas": 0, "index.lifecycle.name": ILM_POLICY}
    es.indices.put_index_template(name="logs-app", index_patterns=["logs-app-*"], priority=500,
                                  template={"settings": index_settings, "mappings": APP_MAPPINGS})
    es.indices.put_index_template(name="k8s-events", index_patterns=["k8s-events-*"], priority=500,
                                  template={"settings": index_settings, "mappings": K8S_MAPPINGS})
    return [f"ilm:{ILM_POLICY}", "template:logs-app", "template:k8s-events"]
