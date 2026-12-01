"""Canal de correlación completo (figura 6): normalización → filtrado → agregación → línea temporal.

La selección de la ventana y la extracción (etapas 1 y 2) están en
:mod:`rca.incidents` y :mod:`rca.extract`; aquí se reciben ya los documentos en
bruto, de modo que el canal puede ejecutarse igual desde Elasticsearch que desde
una instantánea guardada o desde un fichero de pruebas.
"""

from __future__ import annotations

from typing import Any

from .aggregate import aggregate
from .models import Incident, Timeline, TimelineStats
from .noise import filter_noise
from .normalize import normalize_all
from .timeline import build_timeline_events


def correlate(
    raw_docs: list[dict[str, Any]],
    incident: Incident,
    *,
    noise_percentile: float = 95.0,
    burst_gap_s: float = 5.0,
    max_events: int = 150,
) -> Timeline:
    events = [e for e in normalize_all(raw_docs) if incident.window_start <= e.timestamp <= incident.window_end]
    kept, thresholds = filter_noise(events, incident.t0, noise_percentile)
    aggregated = aggregate(kept, burst_gap_s)
    timeline_events, truncated = build_timeline_events(aggregated, max_events)
    return Timeline(
        incident_id=incident.incident_id,
        t0=incident.t0,
        window_start=incident.window_start,
        window_end=incident.window_end,
        events=timeline_events,
        stats=TimelineStats(raw_events=len(events), after_filter=len(kept), aggregated=len(aggregated),
                            in_timeline=len(timeline_events), truncated=truncated),
        params={"noise_percentile": noise_percentile, "burst_gap_s": burst_gap_s, "max_events": max_events,
                "latency_thresholds_ms": {k: round(v, 1) for k, v in thresholds.items()}},
    )
