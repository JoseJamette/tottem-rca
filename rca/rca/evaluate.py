"""Cálculo automático de las métricas de evaluación (RF14, apartado 3.3.4).

Todo se calcula a partir de lo guardado en ``experiments/`` (incidentes, líneas
temporales, resultados de la línea base B y ejecuciones del LLM), sin correcciones
manuales. Las salidas fallidas (esquema inválido, rechazo, error del proveedor)
cuentan como fallo en las métricas de acierto.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

from .models import AnalysisRun, Incident, Timeline
from .runs import load_baseline, load_runs, load_timeline


@dataclass
class RunScore:
    incident_id: str
    scenario: str
    repetition: int
    status: str
    top1_component: bool
    top1_full: bool
    top3_full: bool
    grounded_on_cause: bool
    predicted: str
    expected: str
    input_tokens: int | None
    output_tokens: int | None
    duration_s: float


def cause_events(timeline: Timeline, component: str) -> set[str]:
    """Eventos atribuibles al componente causante (logs suyos o eventos K8s sobre él)."""
    return {e.id for e in timeline.events if e.service == component}


def score_run(run: AnalysisRun, incident: Incident, timeline: Timeline | None) -> RunScore:
    gt = incident.ground_truth
    expected = f"{gt.component}/{gt.fault_type}"
    hyps = sorted((run.parsed_output or {}).get("hipotesis", []), key=lambda h: h.get("rango", 99))
    valid = run.validation.status in ("grounded", "ungrounded") and bool(hyps)
    top1 = hyps[0] if valid else {}
    top1_component = valid and top1.get("componente") == gt.component
    top1_full = top1_component and top1.get("tipo_fallo") == gt.fault_type
    top3_full = valid and any(h.get("componente") == gt.component and h.get("tipo_fallo") == gt.fault_type
                              for h in hyps[:3])
    grounded_on_cause = False
    if run.validation.status == "grounded" and timeline is not None:
        grounded_on_cause = bool(set(top1.get("evidencias", [])) & cause_events(timeline, gt.component))
    return RunScore(
        incident_id=incident.incident_id, scenario=incident.scenario, repetition=run.repetition,
        status=run.validation.status, top1_component=top1_component, top1_full=top1_full, top3_full=top3_full,
        grounded_on_cause=grounded_on_cause,
        predicted=f"{top1.get('componente')}/{top1.get('tipo_fallo')}" if valid else "-",
        expected=expected, input_tokens=run.usage.input_tokens, output_tokens=run.usage.output_tokens,
        duration_s=run.usage.duration_s)


def _pct(numerator: int, denominator: int) -> str:
    return "-" if denominator == 0 else f"{numerator}/{denominator} ({100 * numerator / denominator:.0f} %)"


def evaluate(incidents: list[Incident], runs_dir: Path, group: str, out_dir: Path) -> Path:
    """Escribe ``runs.csv``, ``incidents.csv`` y ``summary.md`` en ``out_dir/<group>``."""
    out = out_dir / group
    out.mkdir(parents=True, exist_ok=True)
    run_rows: list[RunScore] = []
    incident_rows: list[dict] = []
    for incident in incidents:
        timeline = load_timeline(runs_dir, incident.incident_id)
        runs = load_runs(runs_dir, incident.incident_id, group)
        scores = [score_run(r, incident, timeline) for r in runs]
        run_rows.extend(scores)
        baseline = load_baseline(runs_dir, incident.incident_id)
        gt = incident.ground_truth
        b = baseline.verdict if baseline else None
        predictions = {s.predicted for s in scores}
        incident_rows.append({
            "incident_id": incident.incident_id,
            "scenario": incident.scenario,
            "expected": f"{gt.component}/{gt.fault_type}",
            "runs": len(scores),
            "stable": len(scores) > 1 and len(predictions) == 1 and "-" not in predictions,
            "baseline_b": f"{b.component}/{b.fault_type}" if b else "-",
            "baseline_b_component": bool(b and b.component == gt.component),
            "baseline_b_full": bool(b and b.component == gt.component and b.fault_type == gt.fault_type),
            "raw_events": timeline.stats.raw_events if timeline else None,
            "timeline_events": timeline.stats.in_timeline if timeline else None,
            "reduction_pct": round(timeline.stats.reduction_pct, 1) if timeline else None,
        })

    with (out / "runs.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(RunScore.__dataclass_fields__))
        writer.writeheader()
        writer.writerows(asdict(r) for r in run_rows)
    with (out / "incidents.csv").open("w", newline="", encoding="utf-8") as fh:
        if incident_rows:
            writer = csv.DictWriter(fh, fieldnames=list(incident_rows[0]))
            writer.writeheader()
            writer.writerows(incident_rows)

    (out / "summary.md").write_text(render_summary(group, run_rows, incident_rows), encoding="utf-8")
    return out


def render_summary(group: str, run_rows: list[RunScore], incident_rows: list[dict]) -> str:
    by_scenario: dict[str, list[RunScore]] = defaultdict(list)
    inc_by_scenario: dict[str, list[dict]] = defaultdict(list)
    for r in run_rows:
        by_scenario[r.scenario].append(r)
    for i in incident_rows:
        inc_by_scenario[i["scenario"]].append(i)
    scenarios = sorted(set(by_scenario) | set(inc_by_scenario))

    lines = [f"# Resultados — {group}", "",
             "Recuentos y proporciones por escenario (sin contrastes estadísticos; ver apartado 3.3.4).", "",
             "| Escenario | Top-1 comp. | Top-1 comp.+tipo | Top-3 | Fundamentadas en la causa | Esquema válido | "
             "Estables | Línea base B comp. | Línea base B comp.+tipo |",
             "|---|---|---|---|---|---|---|---|---|"]
    for sc in scenarios + ["Total"]:
        rows = run_rows if sc == "Total" else by_scenario[sc]
        incs = incident_rows if sc == "Total" else inc_by_scenario[sc]
        n = len(rows)
        lines.append("| " + " | ".join([
            sc,
            _pct(sum(r.top1_component for r in rows), n),
            _pct(sum(r.top1_full for r in rows), n),
            _pct(sum(r.top3_full for r in rows), n),
            _pct(sum(r.grounded_on_cause for r in rows), n),
            _pct(sum(r.status != "invalid_schema" for r in rows), n),
            _pct(sum(bool(i["stable"]) for i in incs), len(incs)),
            _pct(sum(i["baseline_b_component"] for i in incs), len(incs)),
            _pct(sum(i["baseline_b_full"] for i in incs), len(incs)),
        ]) + " |")

    def mean(values):
        values = [v for v in values if v is not None]
        return "-" if not values else f"{sum(values) / len(values):.1f}"

    lines += ["", "## Coste", "",
              "| Escenario | Eventos en bruto (media) | Eventos en línea temporal (media) | Reducción % (media) | "
              "Tokens entrada (media) | Tokens salida (media) | Segundos (media) |",
              "|---|---|---|---|---|---|---|"]
    for sc in scenarios + ["Total"]:
        rows = run_rows if sc == "Total" else by_scenario[sc]
        incs = incident_rows if sc == "Total" else inc_by_scenario[sc]
        lines.append("| " + " | ".join([
            sc, mean([i["raw_events"] for i in incs]), mean([i["timeline_events"] for i in incs]),
            mean([i["reduction_pct"] for i in incs]), mean([r.input_tokens for r in rows]),
            mean([r.output_tokens for r in rows]), mean([r.duration_s for r in rows]),
        ]) + " |")
    statuses = defaultdict(int)
    for r in run_rows:
        statuses[r.status] += 1
    lines += ["", "## Estado de validación", ""] + [f"- {k}: {v}" for k, v in sorted(statuses.items())]
    return "\n".join(lines) + "\n"
