"""Capturas reproducibles de la interfaz para la memoria y la defensa.

Arranca Streamlit en segundo plano (o usa uno ya abierto con ``--url``), abre cada
vista mediante los parámetros de URL de ``ui/app.py`` y guarda una captura por vista
en ``docs/screens/demo/``. Trabaja solo con datos guardados: no necesita el clúster
ni el modelo de lenguaje.

Uso:
    python experiments/tools/demo_screens.py                 # todas las vistas
    python experiments/tools/demo_screens.py --only E2-02-ui # una vista
    CHROMIUM_PATH=/ruta/a/chrome python experiments/tools/demo_screens.py

Requiere ``pip install playwright`` y un Chromium (``playwright install chromium``).
"""
from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]

# nombre → (parámetros de URL, captura de página completa)
VIEWS: dict[str, tuple[dict, bool]] = {
    "E1-01-ui": ({"incidente": "E1-01", "rep": 1}, True),
    "E2-02-ui": ({"incidente": "E2-02", "rep": 1}, True),
    "E2-02-ui-top": ({"incidente": "E2-02", "rep": 1}, False),
    "E2-02-ui-researcher": ({"incidente": "E2-02", "rep": 1, "investigador": 1}, True),
    "E2-01-ui-researcher": ({"incidente": "E2-01", "rep": 1, "investigador": 1}, True),
    "E3-01-ui-researcher": ({"incidente": "E3-01", "rep": 1, "investigador": 1}, True),
    "E3-04-ui-invalid": ({"incidente": "E3-04", "rep": 1, "investigador": 1}, True),
    "E3-04-ui-timeline": ({"incidente": "E3-04", "rep": 1, "solo_citadas": 0}, True),
}


FULL_HEIGHT_JS = """() => {
  const el = document.querySelector('[data-testid="stMain"]')
          || document.querySelector('[data-testid="stAppViewContainer"]');
  return el ? el.scrollHeight : document.body.scrollHeight;
}"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_streamlit(port: int) -> subprocess.Popen:
    cmd = [sys.executable, "-m", "streamlit", "run", str(REPO / "ui" / "app.py"),
           "--server.headless", "true", "--server.port", str(port),
           "--browser.gatherUsageStats", "false", "--theme.base", "light",
           "--client.toolbarMode", "viewer"]
    proc = subprocess.Popen(cmd, cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    for _ in range(60):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return proc
        except OSError:
            time.sleep(1)
    proc.kill()
    raise SystemExit("Streamlit no arrancó en 60 s")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="Streamlit ya en marcha (si no, se arranca uno)")
    ap.add_argument("--only", nargs="*", help="Nombres de vistas a capturar")
    ap.add_argument("--out", type=Path, default=REPO / "docs" / "screens" / "demo")
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--scale", type=float, default=2)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    proc = None
    url = args.url
    if not url:
        port = free_port()
        proc = start_streamlit(port)
        url = f"http://127.0.0.1:{port}"
    views = {k: v for k, v in VIEWS.items() if not args.only or k in args.only}
    try:
        with sync_playwright() as p:
            exe = os.environ.get("CHROMIUM_PATH")
            browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
            page = browser.new_page(viewport={"width": args.width, "height": 1000},
                                    device_scale_factor=args.scale)
            for name, (params, full) in views.items():
                page.set_viewport_size({"width": args.width, "height": 1000})
                page.goto(f"{url}/?{urlencode(params)}")
                page.get_by_role("combobox", name="Incidente").wait_for(timeout=90_000)
                page.wait_for_selector("canvas, svg.marks", timeout=60_000)
                page.wait_for_timeout(2500)
                if full:  # Streamlit desplaza un contenedor interno, no la página
                    height = page.evaluate(FULL_HEIGHT_JS)
                    page.set_viewport_size({"width": args.width, "height": min(int(height) + 40, 8000)})
                    page.wait_for_timeout(1500)
                path = args.out / f"{name}.png"
                page.screenshot(path=str(path))
                print("captura", path.relative_to(REPO))
            browser.close()
    finally:
        if proc:
            proc.terminate()


if __name__ == "__main__":
    main()
