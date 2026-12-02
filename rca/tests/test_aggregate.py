from conftest import ts

from rca.aggregate import aggregate
from rca.models import Event


def timeout(i, t, service="orders"):
    return Event(event_id=f"{service}-{i}", timestamp=ts(t), service=service, source="app", level="ERROR",
                 event_type="upstream_error", error_type="timeout", upstream="inventory", status_code=504,
                 response_time_ms=2000 + i % 7, correlation_id=f"c{i}")


def test_burst_of_200_identical_timeouts_becomes_one_event():
    # Ejemplo del plan de pruebas (4.2.8)
    events = [timeout(i, i * 0.05) for i in range(200)]
    [agg] = aggregate(events, gap_s=5)
    assert agg.count == 200
    assert agg.first_ts == ts(0) and agg.last_ts == ts(199 * 0.05)
    assert (agg.latency_min_ms, agg.latency_max_ms) == (2000, 2006)
    assert agg.status_codes == [504]
    assert len(agg.sample_correlation_ids) == 3


def test_gap_larger_than_threshold_splits_bursts():
    events = [timeout(1, 0), timeout(2, 4.9), timeout(3, 11)]
    counts = sorted(a.count for a in aggregate(events, gap_s=5))
    assert counts == [1, 2]


def test_interleaved_services_do_not_break_each_other():
    events = []
    for i in range(50):
        events.append(timeout(i, i * 0.5, "orders"))
        events.append(timeout(i, i * 0.5 + 0.1, "gateway"))
    result = aggregate(events, gap_s=5)
    assert sorted((a.service, a.count) for a in result) == [("gateway", 50), ("orders", 50)]
