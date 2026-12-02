"""Etapa 4 — Filtrado de ruido.

Regla (4.2.4): se descartan los eventos INFO de peticiones correctas cuya latencia
no supera el percentil ``p`` (95 por defecto) de ese servicio en el tramo previo a
t0. Se conservan todos los WARN y ERROR, todos los eventos del orquestador y los
eventos de ciclo de vida (arranque o parada de un proceso). Los DEBUG se descartan.

Si un servicio no tiene peticiones en el tramo previo, no hay referencia de
normalidad y se descartan todas sus peticiones INFO (decisión conservadora: sin
referencia no puede afirmarse que una latencia sea anómala).
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime

from .models import Event


def percentile(values: list[float], p: float) -> float:
    """Percentil por interpolación lineal (equivalente a numpy.percentile por defecto)."""
    if not values:
        return math.inf
    ordered = sorted(values)
    rank = (len(ordered) - 1) * p / 100.0
    low, high = math.floor(rank), math.ceil(rank)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def latency_thresholds(events: list[Event], t0: datetime, p: float) -> dict[str, float]:
    """Percentil ``p`` de la latencia de las peticiones correctas de cada servicio antes de t0."""
    before: dict[str, list[float]] = defaultdict(list)
    for e in events:
        if e.timestamp < t0 and e.event_type == "request" and e.response_time_ms is not None:
            before[e.service].append(float(e.response_time_ms))
    return {service: percentile(values, p) for service, values in before.items()}


def filter_noise(events: list[Event], t0: datetime, p: float = 95.0) -> tuple[list[Event], dict[str, float]]:
    """Devuelve los eventos conservados y los umbrales de latencia usados (para trazabilidad)."""
    thresholds = latency_thresholds(events, t0, p)
    kept: list[Event] = []
    for e in events:
        if e.level == "DEBUG":
            continue
        if e.event_type == "request" and e.level == "INFO":
            latency = e.response_time_ms if e.response_time_ms is not None else 0.0
            if latency <= thresholds.get(e.service, math.inf):
                continue
        kept.append(e)
    return kept, thresholds
