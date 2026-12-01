"""Ejecución de los escenarios de fallo E1, E2 y E3 (RF05, RF06).

Cada ejecución sigue el mismo protocolo (4.3.1):

1. Restablecer el estado inicial (réplicas, fallo desactivado, carga base) y esperar
   a que el HPA de orders vuelva a 1 réplica.
2. Mantener ``stabilize_s`` segundos de carga estable (tramo de normalidad).
3. Registrar t0 e inyectar el fallo; revertirlo pasado ``duration_s``.
4. Esperar al final de la ventana y escribir el incidente en
   ``experiments/incidents/<ID>.json`` con la causa real.

Uso::

    python scenarios/run_scenario.py E2 --run 1          # crea E2-01
    python scenarios/run_scenario.py E1 --run 3 --dry-run

Requisitos: ``kubectl`` apuntando a minikube y el paquete ``rca`` instalado (para
los modelos del registro). El runner no escribe nada en los logs de la aplicación.
"""

from __future__ import annotations

import argparse
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "rca"))

from rca.incidents import make_incident, save_incident  # noqa: E402
from rca.models import GroundTruth, InjectedAction  # noqa: E402


class Runner:
    def __init__(self, namespace: str, dry_run: bool):
        self.ns = namespace
        self.dry_run = dry_run

    def log(self, msg: str) -> None:
        print(f"[{datetime.now(UTC).strftime('%H:%M:%S')}] {msg}", flush=True)

    def kubectl(self, *args: str) -> str:
        cmd = ["kubectl", "-n", self.ns, *args]
        self.log("$ " + " ".join(cmd))
        if self.dry_run:
            return ""
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()

    def sleep(self, seconds: float, why: str) -> None:
        self.log(f"esperando {seconds:.0f} s ({why})")
        if not self.dry_run:
            time.sleep(seconds)

    @contextmanager
    def port_forward(self, target: str, remote_port: int):
        if self.dry_run:
            self.log(f"(port-forward {target}:{remote_port})")
            yield "http://127.0.0.1:0"
            return
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            local = s.getsockname()[1]
        proc = subprocess.Popen(["kubectl", "-n", self.ns, "port-forward", target, f"{local}:{remote_port}"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(50):
                try:
                    socket.create_connection(("127.0.0.1", local), timeout=0.2).close()
                    break
                except OSError:
                    time.sleep(0.2)
            yield f"http://127.0.0.1:{local}"
        finally:
            proc.terminate()

    def post(self, base: str, path: str, **kwargs) -> None:
        self.log(f"POST {path} {kwargs.get('json') or kwargs.get('data')}")
        if not self.dry_run:
            httpx.post(base + path, timeout=10, **kwargs).raise_for_status()

    # --- acciones -------------------------------------------------------------------
    def set_users(self, users: int) -> datetime:
        """Cambia la carga; devuelve el instante del cambio (tras abrir el port-forward)."""
        with self.port_forward("svc/locust", 8089) as base:
            at = datetime.now(UTC)
            self.post(base, "/swarm", data={"user_count": users, "spawn_rate": max(5, users // 4),
                                           "host": "http://gateway:8000"})
            return at

    def set_fault(self, delay_ms: int, duration_s: float | None = None) -> datetime:
        """Activa o retira la latencia en inventory; devuelve el instante de la inyección.

        En el estado inicial hay un único pod de inventory, así que el port-forward al
        servicio llega a él.
        """
        with self.port_forward("svc/inventory", 8000) as base:
            body = {"delay_ms": delay_ms, "error_rate": 0.0}
            if duration_s:
                body["duration_s"] = duration_s
            at = datetime.now(UTC)
            self.post(base, "/admin/fault", json=body)
            return at

    def wait_replicas(self, deployment: str, replicas: int, timeout_s: int = 600) -> None:
        self.log(f"esperando a {deployment}={replicas} réplicas listas")
        if self.dry_run:
            return
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            out = self.kubectl("get", "deploy", deployment, "-o",
                               "jsonpath={.status.replicas}/{.status.readyReplicas}")
            total, ready = ((int(x) if x else 0) for x in out.split("/"))
            if total == replicas and ready == replicas:
                return
            time.sleep(5)
        raise TimeoutError(f"{deployment} no llegó a {replicas} réplicas")

    def reset(self, base_users: int) -> None:
        self.log("restableciendo el estado inicial")
        self.kubectl("scale", "deploy/inventory", "--replicas=1")
        self.wait_replicas("inventory", 1)
        self.set_fault(0)
        self.set_users(base_users)
        self.wait_replicas("orders", 1)


def run(scenario: str, run_number: int, dry_run: bool, incidents_dir: Path) -> Path:
    spec_all = yaml.safe_load((REPO / "scenarios" / "scenarios.yaml").read_text(encoding="utf-8"))
    common, spec = spec_all["common"], spec_all[scenario]
    r = Runner(common["namespace"], dry_run)
    incident_id = f"{scenario}-{run_number:02d}"
    r.log(f"=== {incident_id}: {spec['name']} ===")

    r.reset(common["base_users"])
    r.sleep(common["stabilize_s"], "carga estable antes de t0")

    params = {k: v for k, v in spec.items() if k not in ("name", "ground_truth", "window_after_s")}
    r.log(f"inyectando {spec['action']} en {spec['target']}")
    # t0 es el instante de la inyección, medido justo antes de la orden que la provoca.
    if spec["action"] == "scale_to_zero":
        t0 = datetime.now(UTC)
        r.kubectl("scale", f"deploy/{spec['target']}", "--replicas=0")
        r.sleep(spec["duration_s"], "componente caído")
        r.kubectl("scale", f"deploy/{spec['target']}", "--replicas=1")
    elif spec["action"] == "inject_delay":
        # duration_s también se envía al servicio como salvaguarda: el fallo se retira solo.
        t0 = r.set_fault(spec["delay_ms"], spec["duration_s"])
        r.sleep(spec["duration_s"], "latencia activa")
        r.set_fault(0)
    elif spec["action"] == "load_spike":
        t0 = r.set_users(spec["users"])
        r.sleep(spec["duration_s"], "pico de carga")
        r.set_users(common["base_users"])
    else:
        raise ValueError(spec["action"])
    r.log(f"t0 = {t0.isoformat()}")
    ended = datetime.now(UTC)

    remaining = spec["window_after_s"] - (ended - t0).total_seconds()
    r.sleep(max(0.0, remaining) + 15, "fin de la ventana de análisis (+15 s de margen de ingesta)")

    incident = make_incident(
        incident_id, scenario, t0, GroundTruth(**spec["ground_truth"]),
        before_s=common["window_before_s"], after_s=spec["window_after_s"], name=spec["name"],
        action=InjectedAction(description=spec["action"], params=params, started_at=t0, ended_at=ended),
        notes="dry-run" if dry_run else "")
    if dry_run:
        r.log("dry-run: incidente no guardado")
        print(incident.model_dump_json(indent=2))
        return incidents_dir / f"{incident_id}.json"
    path = save_incident(incident, incidents_dir)
    r.log(f"incidente registrado en {path}")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scenario", choices=["E1", "E2", "E3"])
    parser.add_argument("--run", type=int, required=True, help="número de repetición (1–5)")
    parser.add_argument("--dry-run", action="store_true", help="muestra las acciones sin ejecutarlas")
    parser.add_argument("--incidents-dir", type=Path, default=REPO / "experiments" / "incidents")
    args = parser.parse_args()
    run(args.scenario, args.run, args.dry_run, args.incidents_dir)


if __name__ == "__main__":
    main()
