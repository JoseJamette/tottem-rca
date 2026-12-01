"""Interfaz de línea de comandos del motor: ``rca <orden>``.

Órdenes principales (en el orden del protocolo experimental):

    rca setup-es                      plantillas de índice y retención
    rca incidents                     lista los incidentes registrados
    rca snapshot E2-01 | --all        guarda los documentos en bruto de la ventana
    rca correlate E2-01               construye y guarda la línea temporal
    rca baseline E2-01 | --all        aplica la línea base B
    rca prompt E2-01                  muestra la petición exacta que recibiría el LLM
    rca analyze E2-01 --runs 3        análisis con el LLM configurado (o --provider)
    rca evaluate --group anthropic__claude-sonnet-5-5
    rca synth E1 E2 E3                datos sintéticos (EXPERIMENTS_DIR=experiments/samples)
"""

from __future__ import annotations

import argparse
import json
import sys

from .baseline import baseline_b
from .config import Settings, get_settings
from .extract import extract_window, load_snapshot, save_snapshot
from .incidents import list_incidents, load_incident
from .llm.analyzer import analyze, build_request
from .llm.prompt import load_architecture, render_timeline
from .llm.providers import get_provider
from .models import Incident, Timeline
from .pipeline import correlate
from .runs import list_groups, load_timeline, save_baseline, save_run, save_timeline


def _raw_docs(settings: Settings, incident: Incident, source: str) -> list[dict]:
    snapshot = settings.snapshots_dir / f"{incident.incident_id}.jsonl.gz"
    if source == "snapshot" or (source == "auto" and snapshot.exists()):
        return load_snapshot(snapshot)
    return extract_window(settings, incident.window_start, incident.window_end)


def build_timeline(settings: Settings, incident_id: str, source: str = "auto") -> Timeline:
    incident = load_incident(incident_id, settings.incidents_dir)
    timeline = correlate(_raw_docs(settings, incident, source), incident,
                         noise_percentile=settings.noise_percentile, burst_gap_s=settings.burst_gap_s,
                         max_events=settings.max_timeline_events)
    save_timeline(timeline, settings.runs_dir)
    return timeline


def _timeline(settings: Settings, incident_id: str, source: str) -> Timeline:
    if source == "saved":
        saved = load_timeline(settings.runs_dir, incident_id)
        if saved is None:
            sys.exit(f"{incident_id}: no hay línea temporal guardada; ejecute antes `rca correlate`")
        return saved
    return build_timeline(settings, incident_id, source)


def _ids(settings: Settings, args) -> list[str]:
    if getattr(args, "all", False):
        return [i.incident_id for i in list_incidents(settings.incidents_dir)]
    if not args.incident:
        sys.exit("Indique un incidente o --all")
    return [args.incident]


def cmd_setup_es(settings: Settings, args) -> None:
    from .es_setup import setup
    for item in setup(settings):
        print("ok", item)


def cmd_incidents(settings: Settings, args) -> None:
    for i in list_incidents(settings.incidents_dir):
        print(f"{i.incident_id:8} {i.scenario:4} t0={i.t0.isoformat()}  causa={i.ground_truth.component}/"
              f"{i.ground_truth.fault_type}  {i.name}")


def cmd_snapshot(settings: Settings, args) -> None:
    for incident_id in _ids(settings, args):
        incident = load_incident(incident_id, settings.incidents_dir)
        docs = extract_window(settings, incident.window_start, incident.window_end)
        path = save_snapshot(docs, settings.snapshots_dir / f"{incident_id}.jsonl.gz")
        print(f"{incident_id}: {len(docs)} documentos → {path}")


def cmd_correlate(settings: Settings, args) -> None:
    for incident_id in _ids(settings, args):
        timeline = build_timeline(settings, incident_id, args.source)
        s = timeline.stats
        print(f"{incident_id}: {s.raw_events} en bruto → {s.after_filter} tras filtrar → {s.aggregated} agregados "
              f"→ {s.in_timeline} en la línea temporal (reducción {s.reduction_pct:.1f} %, recortados {s.truncated})")
        if args.show:
            print(render_timeline(timeline))


def cmd_baseline(settings: Settings, args) -> None:
    for incident_id in _ids(settings, args):
        result = baseline_b(_timeline(settings, incident_id, args.source))
        save_baseline(result, settings.runs_dir)
        verdict = f"{result.verdict.component}/{result.verdict.fault_type}" if result.verdict else "-"
        print(f"{incident_id}: línea base B → {verdict}  ({result.rule})")


def cmd_prompt(settings: Settings, args) -> None:
    timeline = _timeline(settings, args.incident, args.source)
    request = build_request(timeline, load_architecture(settings.architecture_file), settings.llm_max_output_tokens)
    print("=== SYSTEM ===\n" + request.system)
    print("=== USER ===\n" + request.user)
    if args.schema:
        print("=== SCHEMA ===\n" + json.dumps(request.json_schema, indent=2, ensure_ascii=False))


def cmd_analyze(settings: Settings, args) -> None:
    provider = get_provider(settings, args.provider)
    architecture = load_architecture(settings.architecture_file)
    for incident_id in _ids(settings, args):
        timeline = _timeline(settings, incident_id, args.source)
        runs = analyze(timeline, provider, architecture, repetitions=args.runs,
                       max_output_tokens=settings.llm_max_output_tokens, max_input_tokens=settings.max_input_tokens)
        for run in runs:
            path = save_run(run, settings.runs_dir)
            top1 = run.top1
            verdict = f"{top1.component}/{top1.fault_type}" if top1 else "-"
            print(f"{incident_id} rep {run.repetition}: {run.validation.status:15} top-1={verdict:22} "
                  f"tokens={run.usage.input_tokens}/{run.usage.output_tokens} {run.usage.duration_s:.1f}s → {path}")


def cmd_synth(settings: Settings, args) -> None:
    from datetime import UTC, datetime

    from .incidents import save_incident
    from .synthetic import generate

    t0 = datetime.fromisoformat(args.t0) if args.t0 else datetime(2026, 11, 20, 10, 0, tzinfo=UTC)
    for scenario in args.scenarios:
        incident, docs = generate(scenario, t0, rps=args.rps, seed=args.seed)
        save_incident(incident, settings.incidents_dir)
        path = save_snapshot(docs, settings.snapshots_dir / f"{incident.incident_id}.jsonl.gz")
        print(f"{incident.incident_id}: {len(docs)} documentos sintéticos → {path}")


def cmd_evaluate(settings: Settings, args) -> None:
    from .evaluate import evaluate
    groups = [args.group] if args.group else list_groups(settings.runs_dir)
    incidents = list_incidents(settings.incidents_dir)
    for group in groups:
        out = evaluate(incidents, settings.runs_dir, group, settings.results_dir)
        print((out / "summary.md").read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="rca", description="Motor de RCA de tottem-rca")
    sub = parser.add_subparsers(dest="command", required=True)

    def with_incident(p, allow_all=True):
        p.add_argument("incident", nargs="?")
        if allow_all:
            p.add_argument("--all", action="store_true", help="todos los incidentes registrados")
        p.add_argument("--source", choices=["auto", "es", "snapshot", "saved"], default="auto",
                       help="origen de los eventos: instantánea si existe (auto), ES, o línea temporal guardada")
        return p

    sub.add_parser("setup-es").set_defaults(func=cmd_setup_es)
    sub.add_parser("incidents").set_defaults(func=cmd_incidents)
    p = sub.add_parser("snapshot")
    p.add_argument("incident", nargs="?")
    p.add_argument("--all", action="store_true")
    p.set_defaults(func=cmd_snapshot)
    p = with_incident(sub.add_parser("correlate"))
    p.add_argument("--show", action="store_true", help="imprime la línea temporal")
    p.set_defaults(func=cmd_correlate)
    with_incident(sub.add_parser("baseline")).set_defaults(func=cmd_baseline)
    p = with_incident(sub.add_parser("prompt"), allow_all=False)
    p.add_argument("--schema", action="store_true")
    p.set_defaults(func=cmd_prompt)
    p = with_incident(sub.add_parser("analyze"))
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--provider", choices=["anthropic", "ollama", "openai_compat", "replay"])
    p.set_defaults(func=cmd_analyze)
    p = sub.add_parser("synth", help="genera incidentes sintéticos (pruebas y demostraciones, no evaluación)")
    p.add_argument("scenarios", nargs="+", choices=["E1", "E2", "E3"])
    p.add_argument("--rps", type=float, default=5.0)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--t0", help="ISO 8601 con zona horaria")
    p.set_defaults(func=cmd_synth)
    p = sub.add_parser("evaluate")
    p.add_argument("--group", help="proveedor__modelo; por defecto, todos los grupos con ejecuciones")
    p.set_defaults(func=cmd_evaluate)

    args = parser.parse_args(argv)
    args.func(get_settings(), args)


if __name__ == "__main__":
    main()
