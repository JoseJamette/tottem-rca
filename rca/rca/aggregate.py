"""Etapa 5 — Agregación de ráfagas.

Los eventos con la misma clave (servicio, origen, nivel, tipo, clase de error y
servicio invocado) separados por menos de ``gap_s`` segundos se agrupan en un único
evento con recuento, primer y último instante y latencias mínima, media y máxima.
La agrupación se hace por clave y no por adyacencia global, de modo que dos ráfagas
simultáneas de servicios distintos no se interrumpen entre sí.
"""

from __future__ import annotations

from collections.abc import Hashable

from .models import AggregatedEvent, Event

MAX_SAMPLE_IDS = 3


def aggregation_key(e: Event) -> Hashable:
    return (e.service, e.source, e.level, e.event_type, e.error_type, e.upstream)


class _Burst:
    def __init__(self, first: Event):
        self.events = [first]

    @property
    def last_ts(self):
        return self.events[-1].timestamp

    def to_aggregated(self) -> AggregatedEvent:
        first = self.events[0]
        latencies = [float(e.response_time_ms) for e in self.events if e.response_time_ms is not None]
        correlation_ids = []
        for e in self.events:
            if e.correlation_id and e.correlation_id not in correlation_ids:
                correlation_ids.append(e.correlation_id)
            if len(correlation_ids) == MAX_SAMPLE_IDS:
                break
        return AggregatedEvent(
            first_ts=first.timestamp,
            last_ts=self.last_ts,
            count=len(self.events),
            service=first.service,
            source=first.source,
            level=first.level,
            event_type=first.event_type,
            error_type=first.error_type,
            upstream=first.upstream,
            status_codes=sorted({e.status_code for e in self.events if e.status_code is not None}),
            latency_min_ms=min(latencies) if latencies else None,
            latency_avg_ms=round(sum(latencies) / len(latencies), 1) if latencies else None,
            latency_max_ms=max(latencies) if latencies else None,
            message=first.message,
            pods=sorted({e.pod for e in self.events if e.pod}),
            k8s_objects=sorted({e.k8s_object for e in self.events if e.k8s_object}),
            sample_correlation_ids=correlation_ids,
            source_event_ids=[e.event_id for e in self.events],
        )


def aggregate(events: list[Event], gap_s: float = 5.0) -> list[AggregatedEvent]:
    """Agrupa ``events`` (ordenados por tiempo) en ráfagas; devuelve las ráfagas sin numerar."""
    open_bursts: dict[Hashable, _Burst] = {}
    closed: list[_Burst] = []
    for e in sorted(events, key=lambda ev: (ev.timestamp, ev.event_id)):
        key = aggregation_key(e)
        burst = open_bursts.get(key)
        if burst is not None and (e.timestamp - burst.last_ts).total_seconds() < gap_s:
            burst.events.append(e)
        else:
            if burst is not None:
                closed.append(burst)
            open_bursts[key] = _Burst(e)
    closed.extend(open_bursts.values())
    return [b.to_aggregated() for b in closed]
