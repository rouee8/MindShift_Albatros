"""Reproducible pipeline: raw CSV -> cleaned data -> artefacts + evaluation reports.

Usage:  python pipeline/build.py            (full build, ~1-2 min)
        python pipeline/build.py --fast     (skip the out-of-time evaluations)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sobria import config as C  # noqa: E402
from sobria import evaluation as EV  # noqa: E402
from sobria.data import load_raw, quality_report, clean  # noqa: E402
from sobria.engine import Engine  # noqa: E402
from sobria.insights import build_insights, build_trends  # noqa: E402


def _default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return str(o)


def dump(obj, path: Path):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=_default), encoding="utf-8")


def main(fast: bool = False):
    t0 = time.time()
    C.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    C.REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    print("[1/6] Lecture + rapport qualité des données brutes")
    raw = load_raw()
    dump(quality_report(raw), C.REPORTS_DIR / "data_quality.json")

    print("[2/6] Nettoyage")
    df, log = clean(raw)
    del raw

    print("[3/6] Catalogue, benchmarks, imputation (validation croisée)")
    eng = Engine(df)
    eng.clean_log = log
    eng.save()
    dump(eng.imputation_eval, C.REPORTS_DIR / "imputation_eval.json")

    print("[4/6] Insights + tendances")
    dump(build_insights(eng.catalog, eng.scores, eng.bench_obs), C.PROCESSED_DIR / "insights.json")
    dump(build_trends(df, eng.bench_obs), C.PROCESSED_DIR / "trends.json")

    print("[5/6] Courbes prix de la qualité")
    dump({"workload": EV.workload_price_curve(eng.catalog, eng.scores),
          "per_task": EV.task_price_curves(eng.catalog, eng.scores),
          "reference_mix": EV.REFERENCE_MIX},
         C.PROCESSED_DIR / "price_curves.json")

    if not fast:
        print("[6/6] Évaluations hors-période (modèle d'impact + backtest du routage)")
        dump(EV.eval_impact_model(df), C.REPORTS_DIR / "impact_model_eval.json")
        bt = {str(th): EV.backtest_routing(df, min_rel_quality=th) for th in (0.8, 0.9, 0.95)}
        dump(bt, C.REPORTS_DIR / "routing_backtest.json")
    print(f"Terminé en {time.time() - t0:.0f} s -> {C.PROCESSED_DIR} et {C.REPORTS_DIR}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    main(ap.parse_args().fast)
