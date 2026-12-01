from rca.normalize import get_field, normalize


def test_get_field_flat_and_nested():
    assert get_field({"service.name": "orders"}, "service.name") == "orders"
    assert get_field({"service": {"name": "orders"}}, "service.name") == "orders"
    assert get_field({"k8s": {"reason": "Killing"}}, "k8s.reason") == "Killing"
    assert get_field({}, "service.name", "x") == "x"


def test_app_events_are_typed_from_kind_and_level():
    base = {"@timestamp": "2026-11-20T10:02:14.880Z", "service.name": "orders", "pod.name": "orders-1"}
    timeout = normalize({"_id": "a", "_source": {**base, "log.level": "ERROR", "kind": "upstream_call",
                                                  "error_type": "timeout", "upstream": "inventory",
                                                  "status_code": 504, "response_time_ms": 2003,
                                                  "message": "Timeout calling inventory /stock (attempt 2/3)"}})
    assert (timeout.event_type, timeout.error_type, timeout.upstream) == ("upstream_error", "timeout", "inventory")
    assert timeout.source == "app" and timeout.is_anomalous

    slow = normalize({"_id": "b", "_source": {**base, "log": {"level": "WARN"}, "kind": "request"}})
    assert slow.event_type == "slow_request"
    ok = normalize({"_id": "c", "_source": {**base, "log": {"level": "INFO"}, "kind": "request"}})
    assert ok.event_type == "request" and not ok.is_anomalous


def test_k8s_event():
    ev = normalize({"_id": "k", "_source": {
        "@timestamp": "2026-11-20T10:00:00.150Z", "service": {"name": "inventory"}, "log": {"level": "INFO"},
        "kind": "k8s_event", "message": "Stopping container inventory",
        "k8s": {"reason": "Killing", "object": "inventory-abc"}}})
    assert ev.source == "k8s" and ev.event_type == "k8s:Killing" and ev.k8s_object == "inventory-abc"
    assert ev.is_anomalous  # todos los eventos del orquestador se consideran señal
