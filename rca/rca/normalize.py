"""Etapa 3 — Normalización.

Convierte cada documento en bruto de Elasticsearch (log de aplicación o evento de
Kubernetes) en un :class:`~rca.models.Event` con una estructura común. Acepta tanto
claves planas con puntos (``"service.name"``) como objetos anidados
(``{"service": {"name": ...}}``), porque Filebeat expande las claves al indexar.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .models import Event

_MISSING = object()


def get_field(doc: dict[str, Any], dotted: str, default: Any = None) -> Any:
    """Lee ``dotted`` de ``doc`` admitiendo claves planas, anidadas o mixtas."""
    if dotted in doc:
        return doc[dotted]
    head, _, rest = dotted.partition(".")
    if rest and isinstance(doc.get(head), dict):
        value = get_field(doc[head], rest, _MISSING)
        if value is not _MISSING:
            return value
    # Clave mixta, p. ej. {"log": {"level": ...}} frente a {"log.level": ...} ya cubiertas;
    # queda el caso {"k8s.reason": ...} dentro de un objeto padre.
    return default


def parse_ts(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _app_event_type(kind: str, level: str) -> str:
    """Tipo de evento de aplicación a partir de ``kind`` y del nivel, sin analizar el mensaje."""
    if kind == "request":
        return {"ERROR": "request_failed", "WARN": "slow_request"}.get(level, "request")
    if kind == "upstream_call":
        return "upstream_error" if level == "ERROR" else "upstream_ok"
    return kind or "unknown"


def normalize(raw: dict[str, Any]) -> Event:
    """Normaliza un documento ``{"_id", "_index", "_source"}`` (o solo su ``_source``)."""
    src = raw.get("_source", raw)
    event_id = raw.get("_id") or src.get("event_id") or ""
    kind = get_field(src, "kind", "")
    level = (get_field(src, "log.level") or "INFO").upper()
    if level == "WARNING":
        level = "WARN"

    if kind == "k8s_event":
        reason = get_field(src, "k8s.reason") or "Unknown"
        return Event(
            event_id=event_id,
            timestamp=parse_ts(get_field(src, "@timestamp")),
            service=get_field(src, "service.name") or "cluster",
            source="k8s",
            level=level,
            event_type=f"k8s:{reason}",
            message=get_field(src, "message") or "",
            k8s_object=get_field(src, "k8s.object"),
        )

    return Event(
        event_id=event_id,
        timestamp=parse_ts(get_field(src, "@timestamp")),
        service=get_field(src, "service.name") or "unknown",
        source="app",
        level=level,
        event_type=_app_event_type(kind, level),
        error_type=get_field(src, "error_type") or "none",
        message=get_field(src, "message") or "",
        status_code=get_field(src, "status_code"),
        response_time_ms=get_field(src, "response_time_ms"),
        upstream=get_field(src, "upstream"),
        correlation_id=get_field(src, "correlation_id"),
        pod=get_field(src, "pod.name"),
    )


def normalize_all(raw_docs: list[dict[str, Any]]) -> list[Event]:
    return sorted((normalize(d) for d in raw_docs), key=lambda e: (e.timestamp, e.event_id))
