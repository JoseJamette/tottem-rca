from conftest import ts

from rca.models import AggregatedEvent
from rca.timeline import build_timeline_events


def agg(t, level="INFO", source="app", service="orders"):
    return AggregatedEvent(first_ts=ts(t), last_ts=ts(t), count=1, service=service, source=source, level=level,
                           event_type="x", error_type="none")


def test_events_are_ordered_and_numbered():
    events, truncated = build_timeline_events([agg(5), agg(1), agg(3)])
    assert [e.id for e in events] == ["ev-01", "ev-02", "ev-03"]
    assert [e.first_ts for e in events] == [ts(1), ts(3), ts(5)]
    assert truncated == 0


def test_truncation_keeps_k8s_and_errors_first():
    infos = [agg(i) for i in range(10)]
    important = [agg(50, level="ERROR"), agg(60, source="k8s"), agg(70, level="WARN")]
    events, truncated = build_timeline_events(infos + important, max_events=4)
    assert truncated == 9
    assert [e.level for e in events if e.source == "app"].count("ERROR") == 1
    assert any(e.source == "k8s" for e in events) and any(e.level == "WARN" for e in events)
    assert events[0].first_ts == ts(0)  # el INFO más temprano ocupa el hueco restante
