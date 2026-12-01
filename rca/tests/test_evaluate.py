from conftest import synthetic
from test_analyzer import response_citing

from rca.baseline import baseline_b
from rca.evaluate import evaluate
from rca.llm.analyzer import analyze
from rca.llm.providers.replay_provider import ReplayProvider
from rca.runs import run_group, save_baseline, save_run, save_timeline


def test_metrics_end_to_end(tmp_path, architecture):
    incident, _, timeline = synthetic("E2")
    save_timeline(timeline, tmp_path)
    save_baseline(baseline_b(timeline), tmp_path)
    cause_event = next(e.id for e in timeline.events if e.service == "inventory" and e.level == "WARN")
    right = response_citing(timeline)
    right["hipotesis"][0]["evidencias"] = [cause_event]
    wrong = response_citing(timeline, component="orders", fault="latency")
    provider = ReplayProvider(responses=[right, right, wrong])
    for run in analyze(timeline, provider, architecture, repetitions=3):
        save_run(run, tmp_path)

    out = evaluate([incident], tmp_path, run_group("replay", "replay"), tmp_path / "results")
    summary = (out / "summary.md").read_text()
    # La respuesta errónea tampoco incluye inventory/latency entre sus tres hipótesis.
    assert "| E2 | 2/3 (67 %) | 2/3 (67 %) | 2/3 (67 %) | 2/3 (67 %) | 3/3 (100 %) | 0/1 (0 %) |" in summary
    incidents_csv = (out / "incidents.csv").read_text()
    assert "False" in incidents_csv.splitlines()[1]  # no estable: una repetición difiere
