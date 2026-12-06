"""Engine: builds (or loads) every artefact the app needs, once."""
from __future__ import annotations

import json
from functools import cached_property

import pandas as pd

from . import config as C
from . import quality as Q
from .catalog import build_catalog
from .data import clean


class Engine:
    def __init__(self, df: pd.DataFrame | None = None, end: pd.Timestamp | None = None):
        if df is None:
            df, self.clean_log = clean()
        else:
            self.clean_log = {}
        self.df = df
        self.end = df["date"].max() if end is None else end

    @cached_property
    def bench_obs(self) -> pd.DataFrame:
        return Q.benchmark_matrix(self.df, self.end)

    @cached_property
    def imputation_eval(self) -> dict:
        # evaluate on models with enough observed benchmarks (realistic setting)
        M = self.bench_obs[self.bench_obs.notna().sum(axis=1) >= C.MIN_OBSERVED_BENCHMARKS]
        return Q.evaluate_imputers(M)

    @cached_property
    def imputer(self) -> str:
        return self.imputation_eval["best"]

    @cached_property
    def bench_imp(self) -> pd.DataFrame:
        M = self.bench_obs
        keep = M.notna().sum(axis=1) >= C.MIN_OBSERVED_BENCHMARKS
        imp = Q.impute(M[keep], self.imputer)
        return imp.reindex(M.index)

    @cached_property
    def scores(self) -> pd.DataFrame:
        return Q.task_scores(self.bench_obs, self.bench_imp)

    @cached_property
    def catalog(self) -> pd.DataFrame:
        cat = build_catalog(self.df, self.end)
        cat["n_obs_bench"] = self.bench_obs.notna().sum(axis=1).reindex(cat.index).fillna(0).astype(int)
        return cat

    # ------------------------------------------------------------ persistence
    def save(self) -> None:
        C.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        self.catalog.to_csv(C.PROCESSED_DIR / "catalog.csv")
        self.scores.to_csv(C.PROCESSED_DIR / "task_scores.csv")
        self.bench_obs.to_csv(C.PROCESSED_DIR / "benchmarks_observed.csv")
        self.bench_imp.to_csv(C.PROCESSED_DIR / "benchmarks_imputed.csv")
        (C.PROCESSED_DIR / "meta.json").write_text(json.dumps({
            "catalog_end": str(self.end.date()), "window_days": C.CATALOG_WINDOW_DAYS,
            "imputer": self.imputer, "clean_log": self.clean_log,
        }, indent=2, ensure_ascii=False), encoding="utf-8")


class LoadedEngine:
    """Lightweight engine for the web app: reads artefacts built by pipeline/build.py."""

    def __init__(self):
        p = C.PROCESSED_DIR
        self.catalog = pd.read_csv(p / "catalog.csv", index_col=0)
        self.scores = pd.read_csv(p / "task_scores.csv", index_col=0)
        self.bench_obs = pd.read_csv(p / "benchmarks_observed.csv", index_col=0)
        self.bench_imp = pd.read_csv(p / "benchmarks_imputed.csv", index_col=0)
        self.meta = json.loads((p / "meta.json").read_text(encoding="utf-8"))
