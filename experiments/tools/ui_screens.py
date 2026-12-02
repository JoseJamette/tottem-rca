"""Capturas de la interfaz Streamlit con incidentes y análisis reales.

Uso (con `streamlit run ui/app.py --server.headless true` en http://localhost:8501):
    python experiments/tools/ui_screens.py E2-01 [--rep 1] [--researcher] [--out docs/screens]

Selecciona el incidente y la repetición indicada del análisis guardado y guarda
<id>-ui.png (página completa).
"""
from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]


def pick(page, label: str, text: str) -> None:
    box = page.get_by_role("combobox", name=label)  # selectbox de Streamlit
    box.click()
    page.get_by_role("option").filter(has_text=text).first.click()
    page.wait_for_timeout(2500)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("incident")
    ap.add_argument("--rep", type=int, default=1)
    ap.add_argument("--researcher", action="store_true")
    ap.add_argument("--url", default="http://localhost:8501")
    ap.add_argument("--out", type=Path, default=REPO / "docs" / "screens")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 2000}, device_scale_factor=2)
        page.goto(args.url)
        page.get_by_role("combobox", name="Incidente").wait_for(timeout=60_000)
        page.wait_for_timeout(3000)
        pick(page, "Incidente", args.incident)
        pick(page, "Análisis guardado", f"rep {args.rep} ")
        if args.researcher:
            page.get_by_role("switch", name="Modo investigador").click(force=True)
            page.wait_for_timeout(2500)
        page.wait_for_timeout(2000)
        suffix = "-researcher" if args.researcher else ""
        path = args.out / f"{args.incident}-ui{suffix}.png"
        page.screenshot(path=str(path), full_page=True)
        print("captura", path)
        browser.close()


if __name__ == "__main__":
    main()
