"""Almacenamiento de líneas temporales, resultados de la línea base y ejecuciones (C6).

Estructura en ``experiments/runs/<incidente>/``::

    timeline.json                      línea temporal usada (entrada común)
    baseline_b.json                    resultado de la línea base B
    <proveedor>__<modelo>/rep-01-<run_id>.json   una ejecución del LLM
"""

from __future__ import annotations

import re
from pathlib import Path

from .models import AnalysisRun, BaselineResult, Timeline


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-")


def incident_dir(runs_dir: Path, incident_id: str) -> Path:
    return runs_dir / incident_id


def run_group(provider: str, model: str) -> str:
    return f"{_slug(provider)}__{_slug(model)}"


def save_timeline(timeline: Timeline, runs_dir: Path) -> Path:
    path = incident_dir(runs_dir, timeline.incident_id) / "timeline.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(timeline.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_timeline(runs_dir: Path, incident_id: str) -> Timeline | None:
    path = incident_dir(runs_dir, incident_id) / "timeline.json"
    return Timeline.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else None


def save_baseline(result: BaselineResult, runs_dir: Path) -> Path:
    path = incident_dir(runs_dir, result.incident_id) / "baseline_b.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_baseline(runs_dir: Path, incident_id: str) -> BaselineResult | None:
    path = incident_dir(runs_dir, incident_id) / "baseline_b.json"
    return BaselineResult.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else None


def save_run(run: AnalysisRun, runs_dir: Path) -> Path:
    directory = incident_dir(runs_dir, run.incident_id) / run_group(run.provider, run.model)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"rep-{run.repetition:02d}-{run.run_id}.json"
    path.write_text(run.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_runs(runs_dir: Path, incident_id: str, group: str | None = None) -> list[AnalysisRun]:
    base = incident_dir(runs_dir, incident_id)
    pattern = f"{group}/rep-*.json" if group else "*/rep-*.json"
    runs = [AnalysisRun.model_validate_json(p.read_text(encoding="utf-8")) for p in sorted(base.glob(pattern))]
    return sorted(runs, key=lambda r: (r.created_at, r.repetition))


def list_groups(runs_dir: Path) -> list[str]:
    return sorted({p.parent.name for p in runs_dir.glob("*/*/rep-*.json")})
