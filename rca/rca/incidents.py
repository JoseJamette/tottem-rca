"""Etapa 1 — Selección: registro de incidentes y ventana de análisis.

Cada incidente provocado por ``scenarios/`` se guarda como
``experiments/incidents/<id>.json`` (contrato C3). La ventana es
``[t0 − window_before, t0 + window_after]``; el margen previo aporta comportamiento
normal para el filtrado y para el razonamiento del modelo.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from .models import GroundTruth, Incident, InjectedAction


def make_incident(incident_id: str, scenario: str, t0: datetime, ground_truth: GroundTruth, *,
                  before_s: int = 120, after_s: int = 300, name: str = "",
                  action: InjectedAction | None = None, notes: str = "") -> Incident:
    return Incident(incident_id=incident_id, scenario=scenario, name=name, t0=t0,
                    window_start=t0 - timedelta(seconds=before_s), window_end=t0 + timedelta(seconds=after_s),
                    ground_truth=ground_truth, action=action, notes=notes)


def save_incident(incident: Incident, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{incident.incident_id}.json"
    path.write_text(incident.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_incident(incident_id: str, directory: Path) -> Incident:
    return Incident.model_validate_json((directory / f"{incident_id}.json").read_text(encoding="utf-8"))


def list_incidents(directory: Path) -> list[Incident]:
    if not directory.exists():
        return []
    return sorted((Incident.model_validate_json(p.read_text(encoding="utf-8")) for p in directory.glob("*.json")),
                  key=lambda i: i.incident_id)
