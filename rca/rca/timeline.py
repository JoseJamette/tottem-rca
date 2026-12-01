"""Etapa 6 — Línea temporal.

Ordena los eventos agregados por su primer instante, aplica el límite de tamaño y
los numera (``ev-01``, ``ev-02``…). Estos identificadores son los que el LLM debe
citar como evidencia y los que usa el validador.

Si hay más eventos que ``max_events``, se conservan por prioridad: primero los del
orquestador y los ERROR, después los WARN y por último los INFO; dentro de cada
grupo, los más tempranos. El número de descartados queda en las estadísticas.
"""

from __future__ import annotations

from .models import AggregatedEvent


def _priority(e: AggregatedEvent) -> int:
    if e.source == "k8s" or e.level == "ERROR":
        return 0
    if e.level == "WARN":
        return 1
    return 2


def build_timeline_events(aggregated: list[AggregatedEvent],
                          max_events: int = 150) -> tuple[list[AggregatedEvent], int]:
    """Devuelve los eventos numerados y cuántos se descartaron por el límite."""
    selected = aggregated
    if len(aggregated) > max_events:
        selected = sorted(aggregated, key=lambda e: (_priority(e), e.first_ts))[:max_events]
    ordered = sorted(selected, key=lambda e: (e.first_ts, e.service, e.event_type))
    width = max(2, len(str(len(ordered))))
    numbered = [e.model_copy(update={"id": f"ev-{i:0{width}d}"}) for i, e in enumerate(ordered, start=1)]
    return numbered, len(aggregated) - len(selected)
