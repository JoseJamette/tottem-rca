"""Pruebas de la instrumentación común (contrato C1) sin clúster."""

import json

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from tottem_common import create_app


def logs(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]


@pytest.fixture
def make_client(monkeypatch):
    def factory(**env):
        for key, value in env.items():
            monkeypatch.setenv(key, str(value))
        app = create_app("gateway", generates_correlation_id=True)

        @app.get("/ping")
        async def ping():
            return {"pong": True}

        @app.get("/call")
        async def call(request: Request):
            # Puerto cerrado: conexión rechazada inmediata
            await request.app.state.upstream.request("orders", "GET", "http://127.0.0.1:9/x")

        return TestClient(app)
    return factory


def test_request_log_has_common_schema_and_correlation_id(make_client, capsys):
    with make_client() as client:
        capsys.readouterr()
        response = client.get("/ping")
    [record] = [r for r in logs(capsys) if r["kind"] == "request"]
    assert response.headers["X-Correlation-ID"] == record["correlation_id"]
    for field in ("@timestamp", "service.name", "pod.name", "log.level", "message", "request_id",
                  "status_code", "response_time_ms", "error_type"):
        assert field in record
    assert (record["service.name"], record["log.level"], record["error_type"]) == ("gateway", "INFO", "none")


def test_incoming_correlation_id_is_kept(make_client, capsys):
    with make_client() as client:
        client.get("/ping", headers={"X-Correlation-ID": "abc123"})
    assert any(r.get("correlation_id") == "abc123" for r in logs(capsys))


def test_fault_injection_is_silent_and_produces_slow_warning(make_client, capsys):
    with make_client(SLOW_REQUEST_MS=50) as client:
        capsys.readouterr()
        assert client.post("/admin/fault", json={"delay_ms": 80}).status_code == 200
        assert logs(capsys) == []  # la inyección no deja rastro en los logs de aplicación
        client.get("/ping")
    [record] = [r for r in logs(capsys) if r["kind"] == "request"]
    assert record["log.level"] == "WARN" and record["response_time_ms"] >= 80


def test_upstream_retries_and_failure(make_client, capsys):
    with make_client(UPSTREAM_BACKOFF_BASE_S=0.01) as client:
        capsys.readouterr()
        response = client.get("/call")
    records = logs(capsys)
    attempts = [r for r in records if r["kind"] == "upstream_call"]
    assert response.status_code == 503
    assert [r["message"].split("(")[-1] for r in attempts] == ["attempt 1/3)", "attempt 2/3)", "attempt 3/3)"]
    assert all(r["error_type"] == "connection_refused" and r["upstream"] == "orders" for r in attempts)
    [final] = [r for r in records if r["kind"] == "request"]
    assert (final["log.level"], final["status_code"], final["error_type"]) == ("ERROR", 503, "connection_refused")
