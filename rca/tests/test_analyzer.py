import json

import pytest
from conftest import synthetic

from rca.llm.analyzer import ContextTooLargeError, analyze, build_request
from rca.llm.prompt import PROMPT_VERSION
from rca.llm.providers.replay_provider import ReplayProvider


def response_citing(timeline, component="inventory", fault="latency"):
    first, second, third = (e.id for e in timeline.events[-3:])
    return {"hipotesis": [
        {"rango": 1, "componente": component, "tipo_fallo": fault, "descripcion": "x", "evidencias": [first]},
        {"rango": 2, "componente": "orders", "tipo_fallo": "latency", "descripcion": "y", "evidencias": [second]},
        {"rango": 3, "componente": "gateway", "tipo_fallo": "other", "descripcion": "z", "evidencias": [third]}],
        "explicacion": "e", "sintomas_secundarios": [second], "confianza": "alta"}


def test_prompt_does_not_leak_ground_truth(architecture):
    incident, _, timeline = synthetic("E2")
    request = build_request(timeline, architecture, 1000)
    text = request.system + request.user
    assert incident.incident_id not in text and "E2" not in text
    assert "latencia inducida" not in text.lower() and "sintético" not in text.lower()
    assert all(e.id in request.user for e in timeline.events)


def test_repetitions_are_recorded_with_full_trace(architecture):
    _, _, timeline = synthetic("E2")
    good = response_citing(timeline)
    provider = ReplayProvider(responses=[good, "no json", {**good, "sintomas_secundarios": ["ev-404"]}])
    runs = analyze(timeline, provider, architecture, repetitions=3)
    assert [r.validation.status for r in runs] == ["grounded", "invalid_schema", "ungrounded"]
    assert [r.repetition for r in runs] == [1, 2, 3]
    assert len({r.prompt_sha256 for r in runs}) == 1  # misma entrada en todas las repeticiones
    first = runs[0]
    assert first.prompt_version == PROMPT_VERSION and first.top1.component == "inventory"
    assert json.loads(first.raw_output) == good and runs[1].top1 is None


def test_context_limit(architecture):
    _, _, timeline = synthetic("E2")
    with pytest.raises(ContextTooLargeError):
        build_request(timeline, architecture, 1000, max_input_tokens=100)
