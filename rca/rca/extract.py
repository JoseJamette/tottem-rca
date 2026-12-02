"""Etapa 2 — Extracción de Elasticsearch e instantáneas.

Consulta los índices de logs y de eventos de Kubernetes por intervalo temporal con
el cliente oficial, paginando con *point in time* y ``search_after`` para no perder
documentos aunque la ventana tenga decenas de miles. Las instantáneas
(``experiments/snapshots/<id>.jsonl.gz``) permiten repetir cualquier análisis sin el
clúster.
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import Settings


def es_client(settings: Settings):
    from elasticsearch import Elasticsearch  # importación diferida: los tests no necesitan ES

    password = settings.es_password.get_secret_value() if settings.es_password else None
    return Elasticsearch(
        settings.es_url,
        basic_auth=(settings.es_user, password) if password else None,
        ca_certs=settings.es_ca_certs,
        verify_certs=settings.es_verify_certs,
        request_timeout=60,
    )


def window_query(start: datetime, end: datetime) -> dict[str, Any]:
    return {
        "bool": {
            "filter": [
                {"range": {"@timestamp": {"gte": start.isoformat(), "lte": end.isoformat()}}},
                {"exists": {"field": "service.name"}},
            ]
        }
    }


def iter_window(es, indices: list[str], start: datetime, end: datetime, page_size: int = 2000) -> Iterator[dict]:
    """Recorre todos los documentos de la ventana en orden temporal."""
    pit = es.open_point_in_time(index=",".join(indices), keep_alive="2m", ignore_unavailable=True)
    pit_id = pit["id"]
    search_after = None
    try:
        while True:
            body: dict[str, Any] = {
                "size": page_size,
                "query": window_query(start, end),
                "pit": {"id": pit_id, "keep_alive": "2m"},
                "sort": [{"@timestamp": "asc"}, {"_shard_doc": "asc"}],
            }
            if search_after:
                body["search_after"] = search_after
            response = es.search(**body)
            hits = response["hits"]["hits"]
            if not hits:
                return
            pit_id = response.get("pit_id", pit_id)
            for hit in hits:
                yield {"_id": hit["_id"], "_index": hit["_index"], "_source": hit["_source"]}
            search_after = hits[-1]["sort"]
    finally:
        es.close_point_in_time(id=pit_id)


def extract_window(settings: Settings, start: datetime, end: datetime) -> list[dict]:
    es = es_client(settings)
    return list(iter_window(es, [settings.es_logs_index, settings.es_events_index], start, end,
                            settings.es_page_size))


def save_snapshot(docs: list[dict], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        for doc in docs:
            fh.write(json.dumps(doc, ensure_ascii=False) + "\n")
    return path


def load_snapshot(path: Path) -> list[dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]
