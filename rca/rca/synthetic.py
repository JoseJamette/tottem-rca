"""Generador determinista de incidentes **sintéticos** E1, E2 y E3.

Produce documentos con la misma forma que los que Filebeat y el recolector de
eventos escriben en Elasticsearch, reproduciendo la mecánica de la aplicación
(timeouts de 2 s, dos reintentos con espera exponencial, registro al terminar cada
petición, eventos de Kubernetes y del HPA). Sirve para:

* las pruebas unitarias y de integración del motor sin clúster (4.2.8);
* las muestras de entrada y salida de ``experiments/samples/``;
* demostrar la interfaz sin desplegar nada.

**No son datos experimentales.** Los resultados de la evaluación se obtienen solo
de incidentes reales provocados con ``scenarios/`` en minikube.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Any

from .incidents import make_incident
from .models import GroundTruth, Incident, InjectedAction

SCENARIOS = {
    "E1": {"name": "Caída de pod (sintético)", "truth": ("inventory", "crash"), "after_s": 300},
    "E2": {"name": "Latencia inducida (sintético)", "truth": ("inventory", "latency"), "after_s": 300},
    "E3": {"name": "Capacidad / escalado (sintético)", "truth": ("orders", "capacity"), "after_s": 360},
}
TIMEOUT_S = 2.0
BACKOFF_S = (0.1, 0.2)
PODS = {"gateway": "gateway-6c9f7d8b4-q2lmx", "orders": "orders-7d9f8c6b5-x2kqp",
        "inventory": "inventory-5b8c9d7f6-h7tzn"}


class _Sim:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.docs: list[dict[str, Any]] = []
        self._n = 0

    def _id(self) -> str:
        self._n += 1
        return f"syn-{self._n:07d}"

    def log(self, ts: datetime, service: str, level: str, kind: str, message: str, *, cid: str | None = None,
            status: int | None = None, latency: float | None = None, error: str = "none",
            upstream: str | None = None, pod: str | None = None) -> None:
        # Forma anidada, como la deja Filebeat con expand_keys.
        src: dict[str, Any] = {
            "@timestamp": ts.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "service": {"name": service}, "pod": {"name": pod or PODS[service]}, "log": {"level": level},
            "message": message, "kind": kind, "error_type": error, "schema_version": "1",
        }
        for key, value in (("correlation_id", cid), ("request_id", f"r-{self.rng.getrandbits(36):09x}"),
                           ("status_code", status), ("upstream", upstream)):
            if value is not None:
                src[key] = value
        if latency is not None:
            src["response_time_ms"] = int(round(latency))
        self.docs.append({"_id": self._id(), "_index": "logs-app-synthetic", "_source": src})

    def k8s(self, ts: datetime, service: str, reason: str, kind: str, obj: str, message: str,
            ev_type: str = "Normal") -> None:
        src = {"@timestamp": ts.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
               "service": {"name": service}, "log": {"level": "WARN" if ev_type == "Warning" else "INFO"},
               "message": message, "kind": "k8s_event",
               "k8s": {"reason": reason, "type": ev_type, "kind": kind, "object": obj, "namespace": "app"},
               "schema_version": "1"}
        self.docs.append({"_id": self._id(), "_index": "k8s-events-synthetic", "_source": src})

    def normal_latency(self, base: float) -> float:
        return max(1.0, self.rng.gauss(base, base * 0.25))


def _ok_request(sim: _Sim, t: datetime, cid: str, path: str, service: str, latency: float, upstream=None):
    sim.log(t + timedelta(milliseconds=latency), service, "INFO", "request", f"{path} completed",
            cid=cid, status=200, latency=latency, upstream=upstream)


def _inventory_call(sim: _Sim, t: datetime, cid: str, state: dict) -> tuple[float, str | None]:
    """Llamadas de orders a inventory con reintentos. Devuelve (duración en s, clase de error final)."""
    elapsed = 0.0
    for attempt in range(1, 4):
        start = t + timedelta(seconds=elapsed)
        if state.get("inventory_down"):
            dur = 0.002
            sim.log(start + timedelta(seconds=dur), "orders", "ERROR", "upstream_call",
                    f"Connection refused calling inventory /stock/sku-0{attempt}{cid[-1]} (attempt {attempt}/3)",
                    cid=cid, status=503, latency=dur * 1000, error="connection_refused", upstream="inventory")
            error = "connection_refused"
        else:
            service_time = (state.get("inventory_delay_ms", 0) + sim.normal_latency(3)) / 1000
            if service_time < TIMEOUT_S:
                _ok_request(sim, start, cid, "GET /stock/sku", "inventory", service_time * 1000)
                return elapsed + service_time, None
            # inventory termina (y registra) su petición lenta aunque orders ya haya abandonado
            sim.log(start + timedelta(seconds=service_time), "inventory", "WARN", "request",
                    f"GET /stock/sku completed slowly in {service_time * 1000:.0f} ms",
                    cid=cid, status=200, latency=service_time * 1000)
            dur = TIMEOUT_S + sim.rng.uniform(0.0, 0.006)
            sim.log(start + timedelta(seconds=dur), "orders", "ERROR", "upstream_call",
                    f"Timeout calling inventory /stock/sku (attempt {attempt}/3)",
                    cid=cid, status=504, latency=dur * 1000, error="timeout", upstream="inventory")
            error = "timeout"
        elapsed += dur
        if attempt < 3:
            elapsed += BACKOFF_S[attempt - 1]
    return elapsed, error


def _orders_request(sim: _Sim, t: datetime, cid: str, state: dict) -> tuple[float, int, str]:
    """Una petición a orders. Devuelve (duración en s, código HTTP, clase de error)."""
    if state.get("orders_overloaded") and sim.rng.random() < state.get("overload_ratio", 0.0):
        sim.log(t, "orders", "WARN", "overload", "Rejected POST /orders: 40 requests in flight (limit 40)",
                cid=cid, status=503, latency=0, error="overload")
        return 0.001, 503, "overload"
    queue_s = state.get("orders_queue_ms", 0) / 1000
    cpu_s = sim.normal_latency(12) / 1000
    call_s, error = _inventory_call(sim, t + timedelta(seconds=queue_s + cpu_s), cid, state)
    total = queue_s + cpu_s + call_s
    end = t + timedelta(seconds=total)
    if error:
        status = 503 if error == "connection_refused" else 504
        sim.log(end, "orders", "ERROR", "request", f"POST /orders failed with {status} ({error})",
                cid=cid, status=status, latency=total * 1000, error=error, upstream="inventory")
        return total, status, error
    if total * 1000 > 1000:
        sim.log(end, "orders", "WARN", "request", f"POST /orders completed slowly in {total * 1000:.0f} ms",
                cid=cid, status=200, latency=total * 1000)
    else:
        sim.log(end, "orders", "INFO", "request", "POST /orders completed", cid=cid, status=200, latency=total * 1000)
    return total, 200, "none"


def _gateway_request(sim: _Sim, t: datetime, cid: str, state: dict) -> None:
    elapsed, final_status, final_error = 0.0, 200, "none"
    for attempt in range(1, 4):
        start = t + timedelta(seconds=elapsed)
        dur, status, error = _orders_request(sim, start, cid, state)
        if dur >= TIMEOUT_S:
            dur = TIMEOUT_S + sim.rng.uniform(0.0, 0.004)
            sim.log(start + timedelta(seconds=dur), "gateway", "ERROR", "upstream_call",
                    f"Timeout calling orders /orders (attempt {attempt}/3)", cid=cid, status=504,
                    latency=dur * 1000, error="timeout", upstream="orders")
            final_status, final_error = 504, "timeout"
        elif status >= 500:
            dur += 0.002
            sim.log(start + timedelta(seconds=dur), "gateway", "ERROR", "upstream_call",
                    f"HTTP {status} from orders /orders (attempt {attempt}/3)", cid=cid, status=status,
                    latency=dur * 1000, error="http_5xx", upstream="orders")
            final_status, final_error = status, "http_5xx"
        else:
            total = elapsed + dur + sim.normal_latency(4) / 1000
            level = "WARN" if total > 1.0 else "INFO"
            msg = ("POST /checkout completed" if level == "INFO"
                   else f"POST /checkout completed slowly in {total * 1000:.0f} ms")
            sim.log(t + timedelta(seconds=total), "gateway", level, "request", msg, cid=cid, status=200,
                    latency=total * 1000)
            return
        elapsed += dur
        if attempt < 3:
            elapsed += BACKOFF_S[attempt - 1]
    sim.log(t + timedelta(seconds=elapsed), "gateway", "ERROR", "request",
            f"POST /checkout failed with {final_status} ({final_error})", cid=cid, status=final_status,
            latency=elapsed * 1000, error=final_error, upstream="orders")


def _state_at(scenario: str, rel: float) -> tuple[dict, float]:
    """Estado del sistema y tasa de peticiones (rps relativa) en el instante t0 + rel."""
    state: dict = {}
    load = 1.0
    if scenario == "E1" and 0.3 <= rel < 92.4:  # sin endpoints desde que el pod termina
        state["inventory_down"] = True
    elif scenario == "E2" and 0 <= rel < 180:
        state["inventory_delay_ms"] = 2500
    elif scenario == "E3" and 0 <= rel < 240:
        load = 6.0
        if rel < 50:  # saturación hasta que el HPA añade réplicas y están listas
            ramp = min(1.0, rel / 25)
            state["orders_queue_ms"] = 2600 * ramp
            state["orders_overloaded"] = rel > 8
            state["overload_ratio"] = 0.45 * ramp
        elif rel < 65:
            state["orders_queue_ms"] = 300
    return state, load


def generate(scenario: str, t0: datetime, *, rps: float = 20.0, seed: int = 7,
             incident_id: str | None = None) -> tuple[Incident, list[dict]]:
    """Genera un incidente sintético y sus documentos en bruto."""
    spec = SCENARIOS[scenario]
    incident = make_incident(
        incident_id or f"SYN-{scenario}", scenario, t0, GroundTruth(component=spec["truth"][0],
                                                                    fault_type=spec["truth"][1]),
        before_s=120, after_s=spec["after_s"], name=spec["name"],
        action=InjectedAction(description="simulación", params={"rps": rps, "seed": seed}, started_at=t0),
        notes="Datos sintéticos generados por rca.synthetic; no proceden del clúster.")
    sim = _Sim(seed)
    rel = -120.0
    while rel < spec["after_s"]:
        state, load = _state_at(scenario, rel)
        step = 1.0 / (rps * load)
        t = t0 + timedelta(seconds=rel)
        _gateway_request(sim, t, f"{sim.rng.getrandbits(48):012x}", state)
        rel += sim.rng.expovariate(1.0 / step)

    s = lambda sec: t0 + timedelta(seconds=sec)  # noqa: E731
    if scenario == "E1":
        sim.k8s(s(0.15), "inventory", "ScalingReplicaSet", "Deployment", "inventory",
                "Scaled down replica set inventory-5b8c9d7f6 from 1 to 0")
        sim.k8s(s(0.20), "inventory", "SuccessfulDelete", "ReplicaSet", "inventory-5b8c9d7f6",
                "Deleted pod: inventory-5b8c9d7f6-h7tzn")
        sim.k8s(s(0.25), "inventory", "Killing", "Pod", "inventory-5b8c9d7f6-h7tzn", "Stopping container inventory")
        sim.k8s(s(90.1), "inventory", "ScalingReplicaSet", "Deployment", "inventory",
                "Scaled up replica set inventory-5b8c9d7f6 from 0 to 1")
        sim.k8s(s(90.2), "inventory", "SuccessfulCreate", "ReplicaSet", "inventory-5b8c9d7f6",
                "Created pod: inventory-5b8c9d7f6-9wq4d")
        sim.k8s(s(90.3), "inventory", "Scheduled", "Pod", "inventory-5b8c9d7f6-9wq4d",
                "Successfully assigned app/inventory-5b8c9d7f6-9wq4d to minikube")
        sim.k8s(s(91.0), "inventory", "Started", "Pod", "inventory-5b8c9d7f6-9wq4d", "Started container inventory")
        sim.log(s(92.4), "inventory", "INFO", "lifecycle", "inventory started", pod="inventory-5b8c9d7f6-9wq4d")
    elif scenario == "E3":
        sim.k8s(s(31.0), "orders", "SuccessfulRescale", "HorizontalPodAutoscaler", "orders",
                "New size: 3; reason: cpu resource utilization (percentage of request) above target")
        sim.k8s(s(31.1), "orders", "ScalingReplicaSet", "Deployment", "orders",
                "Scaled up replica set orders-7d9f8c6b5 from 1 to 3")
        sim.k8s(s(31.2), "orders", "SuccessfulCreate", "ReplicaSet", "orders-7d9f8c6b5",
                "Created pod: orders-7d9f8c6b5-k4m2c")
        sim.k8s(s(41.5), "orders", "Unhealthy", "Pod", "orders-7d9f8c6b5-k4m2c",
                "Readiness probe failed: context deadline exceeded", ev_type="Warning")
        sim.k8s(s(300.0), "orders", "SuccessfulRescale", "HorizontalPodAutoscaler", "orders",
                "New size: 1; reason: All metrics below target")
    sim.docs.sort(key=lambda d: d["_source"]["@timestamp"])
    return incident, sim.docs
