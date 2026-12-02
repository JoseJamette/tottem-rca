"""Modelos de datos del motor de RCA (contratos C3, C4 y C6).

Todas las etapas del motor intercambian estos modelos. Son inmutables en la
práctica (las etapas devuelven listas nuevas) y serializables a JSON, de modo que
cada paso puede guardarse y repetirse.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SCHEMA_VERSION = "1"

FaultType = Literal["crash", "latency", "capacity", "other"]
Source = Literal["app", "k8s"]
Level = Literal["DEBUG", "INFO", "WARN", "ERROR"]

FAULT_TYPES: tuple[str, ...] = ("crash", "latency", "capacity", "other")


# --------------------------------------------------------------------------- C3
class GroundTruth(BaseModel):
    """Causa real conocida de antemano. Nunca se incluye en el prompt."""

    component: str
    fault_type: FaultType


class InjectedAction(BaseModel):
    description: str
    params: dict = Field(default_factory=dict)
    started_at: datetime
    ended_at: datetime | None = None


class Incident(BaseModel):
    """Registro de un incidente provocado (RF05, RF06)."""

    schema_version: str = SCHEMA_VERSION
    incident_id: str = Field(..., examples=["E2-01"])
    scenario: str = Field(..., examples=["E2"])
    name: str = ""
    t0: datetime
    window_start: datetime
    window_end: datetime
    ground_truth: GroundTruth
    action: InjectedAction | None = None
    notes: str = ""


# --------------------------------------------------------------------------- C4
class Event(BaseModel):
    """Evento normalizado: estructura común para logs de aplicación y eventos de Kubernetes."""

    event_id: str
    timestamp: datetime
    service: str
    source: Source
    level: Level
    event_type: str = Field(..., description="request, slow_request, upstream_error, overload, k8s:<Reason>…")
    error_type: str = "none"
    message: str = ""
    status_code: int | None = None
    response_time_ms: float | None = None
    upstream: str | None = None
    correlation_id: str | None = None
    pod: str | None = None
    k8s_object: str | None = None

    @property
    def is_anomalous(self) -> bool:
        """Anómalo = WARN/ERROR o cualquier evento del orquestador (criterio de la línea base B)."""
        return self.source == "k8s" or self.level in ("WARN", "ERROR")


class AggregatedEvent(BaseModel):
    """Ráfaga de eventos equivalentes agrupados (etapa 5)."""

    id: str = Field("", description="Identificador citable ev-NN, asignado en la etapa 6")
    first_ts: datetime
    last_ts: datetime
    count: int
    service: str
    source: Source
    level: Level
    event_type: str
    error_type: str
    upstream: str | None = None
    status_codes: list[int] = Field(default_factory=list)
    latency_min_ms: float | None = None
    latency_avg_ms: float | None = None
    latency_max_ms: float | None = None
    message: str = Field("", description="Mensaje de un evento representativo (el primero)")
    pods: list[str] = Field(default_factory=list)
    k8s_objects: list[str] = Field(default_factory=list)
    sample_correlation_ids: list[str] = Field(default_factory=list)
    source_event_ids: list[str] = Field(default_factory=list, exclude=True)

    @property
    def is_anomalous(self) -> bool:
        return self.source == "k8s" or self.level in ("WARN", "ERROR")


class TimelineStats(BaseModel):
    raw_events: int
    after_filter: int
    aggregated: int
    in_timeline: int
    truncated: int

    @property
    def reduction_pct(self) -> float:
        return 0.0 if self.raw_events == 0 else 100.0 * (1 - self.in_timeline / self.raw_events)


class Timeline(BaseModel):
    """Línea temporal ordenada y numerada: la entrada común de la línea base B y del LLM."""

    schema_version: str = SCHEMA_VERSION
    incident_id: str
    t0: datetime
    window_start: datetime
    window_end: datetime
    events: list[AggregatedEvent]
    stats: TimelineStats
    params: dict = Field(default_factory=dict)

    def ids(self) -> set[str]:
        return {e.id for e in self.events}

    def get(self, event_id: str) -> AggregatedEvent | None:
        return next((e for e in self.events if e.id == event_id), None)


# --------------------------------------------------------------------------- C6
class Verdict(BaseModel):
    """Hipótesis principal reducida a (componente, tipo), común a línea base y LLM."""

    component: str
    fault_type: str


class BaselineResult(BaseModel):
    incident_id: str
    method: Literal["baseline_b"] = "baseline_b"
    verdict: Verdict | None
    evidence_event: str | None = Field(None, description="ev-NN del primer evento anómalo")
    rule: str = ""


class Validation(BaseModel):
    status: Literal["grounded", "ungrounded", "invalid_schema", "refused", "provider_error"]
    issues: list[str] = Field(default_factory=list)
    cited_ids: list[str] = Field(default_factory=list)
    missing_ids: list[str] = Field(default_factory=list)


class LLMUsage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    duration_s: float


class AnalysisRun(BaseModel):
    """Registro completo de una ejecución del análisis con LLM (trazabilidad y RF13)."""

    schema_version: str = SCHEMA_VERSION
    run_id: str
    incident_id: str
    repetition: int
    created_at: datetime
    provider: str
    model: str
    served_model: str | None = None
    prompt_version: str
    prompt_sha256: str
    system_prompt: str
    user_prompt: str
    output_schema: dict
    provider_params: dict = Field(default_factory=dict)
    raw_output: str | None
    stop_reason: str | None = None
    parsed_output: dict | None = None
    validation: Validation
    usage: LLMUsage
    timeline_stats: TimelineStats
    error: str | None = None

    @property
    def top1(self) -> Verdict | None:
        if not self.parsed_output or self.validation.status in ("invalid_schema", "refused", "provider_error"):
            return None
        hyps = sorted(self.parsed_output.get("hipotesis", []), key=lambda h: h.get("rango", 99))
        if not hyps:
            return None
        return Verdict(component=hyps[0]["componente"], fault_type=hyps[0]["tipo_fallo"])
