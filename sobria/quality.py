"""Task-specific quality scores, with validated imputation of missing benchmarks.

Benchmarks are absolute percentages and are stable over time for a given model
(unlike the Intelligence Index, which was rescaled in January 2026), so we take
each model's most recent observed value up to the catalogue date.

Some catalogue models miss a few benchmarks. Instead of silently dropping them
we impute the gaps from the other benchmarks of the same model (benchmarks are
strongly correlated, r = 0.6-0.96). The imputer is *chosen by masked-entry
cross-validation* among simple, explainable candidates, and every imputed value
is flagged in the API/UI.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import warnings

from sklearn.exceptions import ConvergenceWarning
from sklearn.experimental import enable_iterative_imputer  # noqa: F401
from sklearn.impute import IterativeImputer, KNNImputer
from sklearn.linear_model import BayesianRidge

from . import config as C

BENCH_KEYS = list(C.BENCHMARKS)
warnings.filterwarnings("ignore", category=ConvergenceWarning)


def benchmark_matrix(df: pd.DataFrame, end: pd.Timestamp | None = None) -> pd.DataFrame:
    """Most recent observed value of each benchmark, per model (models x benchmarks)."""
    d = df if end is None else df[df["date"] <= end]
    d = d.sort_values("date")
    return d.groupby(C.C_MODEL)[BENCH_KEYS].last()


# ---------------------------------------------------------------- imputers
def _impute_mean(M: pd.DataFrame) -> pd.DataFrame:
    return M.fillna(M.mean())


def _impute_knn(M: pd.DataFrame, k: int = 5) -> pd.DataFrame:
    mu, sd = M.mean(), M.std().replace(0, 1)
    Z = (M - mu) / sd
    out = KNNImputer(n_neighbors=k, weights="distance").fit_transform(Z)
    return pd.DataFrame(out, index=M.index, columns=M.columns) * sd + mu


def _impute_iterative(M: pd.DataFrame) -> pd.DataFrame:
    imp = IterativeImputer(estimator=BayesianRidge(), max_iter=30, random_state=0,
                           min_value=0, max_value=100)
    out = imp.fit_transform(M)
    return pd.DataFrame(out, index=M.index, columns=M.columns)


def _impute_lowrank(M: pd.DataFrame, rank: int = 2, iters: int = 200) -> pd.DataFrame:
    """Soft low-rank matrix completion ('models have a few latent abilities')."""
    mu, sd = M.mean(), M.std().replace(0, 1)
    Z = ((M - mu) / sd).to_numpy()
    mask = ~np.isnan(Z)
    X = np.where(mask, Z, 0.0)
    for _ in range(iters):
        U, s, Vt = np.linalg.svd(X, full_matrices=False)
        L = (U[:, :rank] * s[:rank]) @ Vt[:rank]
        X = np.where(mask, Z, L)
    return pd.DataFrame(L, index=M.index, columns=M.columns) * sd + mu


IMPUTERS = {
    "moyenne par benchmark (référence)": _impute_mean,
    "KNN (k=5)": _impute_knn,
    "Iterative (BayesianRidge)": _impute_iterative,
    "Low-rank (rang 2)": _impute_lowrank,
}


def evaluate_imputers(M: pd.DataFrame, frac: float = 0.15, repeats: int = 20,
                      seed: int = 0) -> dict:
    """Masked-entry CV: hide observed cells, impute, measure MAE (points of %)."""
    rng = np.random.default_rng(seed)
    obs = np.argwhere(M.notna().to_numpy())
    res = {name: [] for name in IMPUTERS}
    per_bench = {name: {b: [] for b in M.columns} for name in IMPUTERS}
    for _ in range(repeats):
        pick = obs[rng.choice(len(obs), int(frac * len(obs)), replace=False)]
        Mm = M.to_numpy(dtype=float, copy=True)
        truth = Mm[pick[:, 0], pick[:, 1]].copy()
        Mm[pick[:, 0], pick[:, 1]] = np.nan
        Mm = pd.DataFrame(Mm, index=M.index, columns=M.columns)
        for name, fn in IMPUTERS.items():
            pred = fn(Mm).to_numpy()[pick[:, 0], pick[:, 1]]
            err = np.abs(pred - truth)
            res[name].append(float(err.mean()))
            for j, e in zip(pick[:, 1], err):
                per_bench[name][M.columns[j]].append(float(e))
    summary = {name: {"mae": float(np.mean(v)), "mae_std": float(np.std(v))}
               for name, v in res.items()}
    best = min(summary, key=lambda n: summary[n]["mae"])
    return {
        "protocol": f"{repeats} répétitions, {int(frac*100)} % des cellules observées masquées",
        "n_models": int(len(M)), "n_observed_cells": int(len(obs)),
        "results": summary, "best": best,
        "best_per_benchmark_mae": {b: float(np.mean(v)) for b, v in per_bench[best].items() if v},
    }


def impute(M: pd.DataFrame, method: str) -> pd.DataFrame:
    """Impute gaps; benchmarks with no observation at all stay missing
    (at early dates some benchmarks did not exist yet)."""
    cols = M.columns[M.notna().any()]
    out = M.copy()
    out[cols] = IMPUTERS[method](M[cols]).clip(0, 100)
    return out


# ---------------------------------------------------------------- task scores
def task_scores(M_obs: pd.DataFrame, M_imp: pd.DataFrame) -> pd.DataFrame:
    """Weighted task scores (0-100) + share of the score that relies on imputation."""
    out = {}
    for task, spec in C.TASKS.items():
        w = pd.Series(spec["weights"])
        out[task] = (M_imp[w.index] * w).sum(axis=1) / w.sum()
        imputed_w = (M_obs[w.index].isna() * w).sum(axis=1) / w.sum()
        out[f"{task}__imputed"] = imputed_w
    return pd.DataFrame(out)
