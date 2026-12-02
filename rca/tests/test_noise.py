from conftest import ts

from rca.models import Event
from rca.noise import filter_noise, percentile


def ev(i, t, *, level="INFO", event_type="request", latency=10.0, service="orders", source="app"):
    return Event(event_id=str(i), timestamp=ts(t), service=service, source=source, level=level,
                 event_type=event_type, response_time_ms=latency)


def test_percentile_matches_linear_interpolation():
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([5], 95) == 5


def test_filter_keeps_anomalies_and_slow_info_only():
    before = [ev(i, -100 + i, latency=10 + (i % 10)) for i in range(100)]  # p95 ≈ 19
    after = [
        ev("fast", 5, latency=12),                     # INFO normal → se descarta
        ev("slow-info", 6, latency=400),               # INFO por encima del p95 → se conserva
        ev("warn", 7, level="WARN", event_type="slow_request", latency=1500),
        ev("err", 8, level="ERROR", event_type="upstream_error"),
        ev("k8s", 9, event_type="k8s:Killing", source="k8s", latency=None),
        ev("dbg", 10, level="DEBUG", event_type="upstream_ok"),
    ]
    kept, thresholds = filter_noise(before + after, ts(0), 95)
    kept_ids = {e.event_id for e in kept}
    assert {"slow-info", "warn", "err", "k8s"} <= kept_ids
    assert "fast" not in kept_ids and "dbg" not in kept_ids
    assert 18 < thresholds["orders"] < 20


def test_service_without_reference_drops_its_info_requests():
    kept, thresholds = filter_noise([ev("x", 5, service="inventory", latency=900)], ts(0))
    assert kept == [] and "inventory" not in thresholds
