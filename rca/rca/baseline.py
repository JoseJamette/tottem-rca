"""Línea base B: correlación temporal sin LLM (4.2.4, 3.3.4).

Regla determinista sobre la misma línea temporal que recibe el LLM: la causa es el
servicio del primer evento anómalo posterior a t0, y el tipo de fallo se deduce de
la clase del evento. No se ajusta con conocimiento de los escenarios: es el término
de comparación que aísla la aportación del modelo de lenguaje.
"""

from __future__ import annotations

from .models import AggregatedEvent, BaselineResult, Timeline, Verdict

# Razones de Kubernetes que indican pérdida o terminación de un componente.
K8S_CRASH_REASONS = {
    "Killing", "SuccessfulDelete", "BackOff", "Unhealthy",
    "Failed", "FailedKillPod", "OOMKilling", "Evicted", "NodeNotReady",
}
K8S_CAPACITY_REASONS = {"SuccessfulRescale", "FailedScheduling", "FailedGetResourceMetric"}


def fault_type_of(e: AggregatedEvent) -> str:
    """Correspondencia señal → tipo de fallo (tabla de la sección 3.3 del plan)."""
    if e.source == "k8s":
        reason = e.event_type.removeprefix("k8s:")
        if reason == "ScalingReplicaSet":  # el mismo motivo sirve para subir y bajar réplicas
            return "capacity" if "Scaled up" in e.message else "crash"
        if reason in K8S_CAPACITY_REASONS:
            return "capacity"
        if reason in K8S_CRASH_REASONS:
            return "crash"
        return "other"
    if e.error_type == "connection_refused":
        return "crash"
    if e.error_type == "timeout" or e.event_type == "slow_request":
        return "latency"
    if e.error_type == "overload" or e.event_type == "overload":
        return "capacity"
    return "other"


def baseline_b(timeline: Timeline) -> BaselineResult:
    for e in timeline.events:  # ya ordenados por first_ts
        if e.first_ts >= timeline.t0 and e.is_anomalous:
            return BaselineResult(
                incident_id=timeline.incident_id,
                verdict=Verdict(component=e.service, fault_type=fault_type_of(e)),
                evidence_event=e.id,
                rule=f"primer evento anómalo tras t0: {e.id} ({e.service}, {e.event_type}, {e.error_type})",
            )
    return BaselineResult(incident_id=timeline.incident_id, verdict=None, rule="sin eventos anómalos tras t0")
