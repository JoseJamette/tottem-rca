"""Criterio del hito H5 sobre datos sintéticos: la línea temporal contiene el evento
de la causa y reduce el volumen más de un 90 %."""

import pytest
from conftest import synthetic

from rca.baseline import baseline_b


@pytest.mark.parametrize("scenario", ["E1", "E2", "E3"])
def test_reduction_and_cause_present(scenario):
    incident, _, timeline = synthetic(scenario)
    assert timeline.stats.reduction_pct > 90
    assert timeline.stats.in_timeline <= 150
    cause = incident.ground_truth.component
    assert any(e.service == cause and e.is_anomalous and e.first_ts >= incident.t0 for e in timeline.events)


def test_e1_k8s_events_precede_errors():
    incident, _, timeline = synthetic("E1")
    after = [e for e in timeline.events if e.first_ts >= incident.t0 and e.is_anomalous]
    assert after[0].source == "k8s" and after[0].service == "inventory"


def test_baseline_b_behaviour_on_synthetic_scenarios():
    # E1: el primer evento anómalo es la eliminación del pod de inventory.
    assert baseline_b(synthetic("E1")[2]).verdict.model_dump() == {"component": "inventory", "fault_type": "crash"}
    # E2: el timeout de la pasarela se registra antes que la petición lenta de inventory,
    # así que la regla atribuye la causa a un síntoma (comportamiento previsto en 4.3.2).
    e2 = baseline_b(synthetic("E2")[2]).verdict
    assert e2.component != "inventory" and e2.fault_type == "latency"


def test_correlation_ids_link_services():
    _, docs, _ = synthetic("E2")
    cid = next(d["_source"]["correlation_id"] for d in docs if d["_source"].get("correlation_id"))
    services = {d["_source"]["service"]["name"] for d in docs if d["_source"].get("correlation_id") == cid}
    assert services == {"gateway", "orders", "inventory"}
