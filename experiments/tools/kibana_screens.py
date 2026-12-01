"""Capturas de Kibana (Discover) para la ventana de un incidente real.

Uso (con `make kibana-forward` activo y ES_PASSWORD en .env):
    python experiments/tools/kibana_screens.py E1-01 [--out docs/screens]

Genera:
  <id>-kibana-errors.png       logs-app-*, nivel WARN/ERROR en [t0-2 min, t0+5 min]
  <id>-kibana-k8s-events.png   k8s-events-* en la misma ventana
  kibana-correlation-id.png    una petición reconstruida por correlation_id en A, B y C
"""
from __future__ import annotations

import argparse
import base64
import sys
from pathlib import Path
from urllib.parse import quote

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "rca"))

from playwright.sync_api import sync_playwright  # noqa: E402

from rca.config import get_settings  # noqa: E402
from rca.extract import es_client  # noqa: E402
from rca.incidents import load_incident  # noqa: E402

KIBANA = "https://localhost:5601"


def discover_url(view: str, start: str, end: str, query: str, columns: list[str]) -> str:
    cols = ",".join(columns)
    a = (f"(columns:!({cols}),dataSource:(dataViewId:{view},type:dataView),"
         f"query:(language:kuery,query:'{query}'),sort:!(!('@timestamp',asc)))")
    g = f"(time:(from:'{start}',to:'{end}'))"
    return f"{KIBANA}/app/discover#/?_g={quote(g, safe='():,!')}&_a={quote(a, safe='():,!')}"


def shoot(page, url: str, path: Path) -> None:
    page.goto(url)
    page.wait_for_selector("[data-test-subj='discoverDocTable'], [data-test-subj='docTable'], .euiDataGrid",
                           timeout=90_000)
    page.wait_for_timeout(4000)
    dismiss = page.get_by_role("button", name="Dismiss")  # aviso de telemetría de Kibana
    if dismiss.count():
        dismiss.first.click()
        page.wait_for_timeout(500)
    page.screenshot(path=str(path))
    print("captura", path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("incident")
    ap.add_argument("--out", type=Path, default=REPO / "docs" / "screens")
    args = ap.parse_args()
    settings = get_settings()
    inc = load_incident(args.incident, settings.incidents_dir)
    start, end = inc.window_start.isoformat(), inc.window_end.isoformat()
    args.out.mkdir(parents=True, exist_ok=True)

    # Un correlation_id de una petición fallida dentro de la ventana.
    es = es_client(settings)
    hit = es.search(index="logs-app-*", size=1, sort=[{"@timestamp": "asc"}], query={"bool": {"filter": [
        {"range": {"@timestamp": {"gte": inc.t0.isoformat(), "lte": end}}},
        {"term": {"service.name": "gateway"}}, {"term": {"log.level": "ERROR"}},
        {"term": {"kind": "request"}}]}})["hits"]["hits"]
    cid = hit[0]["_source"]["correlation_id"] if hit else None

    pw = settings.es_password.get_secret_value()
    auth = base64.b64encode(f"{settings.es_user}:{pw}".encode()).decode()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(ignore_https_errors=True, viewport={"width": 1600, "height": 900},
                                  device_scale_factor=2, timezone_id="UTC",
                                  extra_http_headers={"Authorization": f"Basic {auth}"})
        page = ctx.new_page()
        cols = ["service.name", "log.level", "kind", "error_type", "upstream", "response_time_ms", "message"]
        shoot(page, discover_url("logs-app", start, end, "log.level:(WARN or ERROR)", cols),
              args.out / f"{args.incident}-kibana-errors.png")
        shoot(page, discover_url("k8s-events", start, end, "", ["service.name", "k8s.reason", "k8s.kind", "message"]),
              args.out / f"{args.incident}-kibana-k8s-events.png")
        if cid:
            shoot(page, discover_url("logs-app", start, end, f'correlation_id:"{cid}"',
                                     ["service.name", "log.level", "kind", "request_id", "error_type", "message"]),
                  args.out / f"{args.incident}-kibana-correlation-id.png")
        browser.close()


if __name__ == "__main__":
    main()
