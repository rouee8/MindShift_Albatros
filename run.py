"""One-command launcher:  python run.py  [--port 8000] [--rebuild] [--no-browser]

Builds the processed artefacts on first run (from master_environmental_dataset.csv),
then serves the SobrIA web app at http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import threading
import webbrowser

import uvicorn

from sobria import config as C


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--rebuild", action="store_true", help="recompute all artefacts")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()

    needed = [C.PROCESSED_DIR / "catalog.csv", C.REPORTS_DIR / "routing_backtest.json"]
    if a.rebuild or not all(p.exists() for p in needed):
        print("Construction des artefacts (première exécution, ~2 min)...")
        from pipeline.build import main as build
        build(fast=False)

    from sobria.api import create_app
    url = f"http://{a.host}:{a.port}"
    if not a.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"SobrIA -> {url}")
    uvicorn.run(create_app(), host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
