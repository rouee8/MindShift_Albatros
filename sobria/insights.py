"""Data-driven findings and time trends shown in the 'Observatoire'."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C
from .catalog import impacts

# Same model weights served by two configurations (verified: identical
# benchmark scores in the dataset, different host or serving mode).
HOST_PAIRS = [
    ("DeepSeek V3 (Azure)", "DeepSeek V3 (DeepSeek)", "Même modèle, hébergeur différent"),
    ("Gemini 2.5 Pro (AI Studio)", "Gemini 2.5 Pro Vertex", "Même modèle, point d'accès différent"),
    ("Llama 3.1 70B Latency Optimized", "Llama 3.1 70B Standard", "Même modèle, mode de service différent"),
    ("Llama 3.1 405B Latency Optimized", "Llama 3.1 405B Standard", "Même modèle, mode de service différent"),
    ("Grok 3 mini Reasoning (high)", "Grok 3 mini Reasoning (high) Fast", "Même modèle, mode de service différent"),
]

REASONING_FAMILIES = {
    "GPT-5": ["GPT-5 (minimal)", "GPT-5 (low)", "GPT-5 (medium)", "GPT-5 (high)"],
    "GPT-5 mini": ["GPT-5 mini (minimal)", "GPT-5 mini (medium)", "GPT-5 mini (high)"],
    "GPT-5 nano": ["GPT-5 nano (minimal)", "GPT-5 nano (medium)", "GPT-5 nano (high)"],
}


def energy_at(df: pd.DataFrame, tokens: float = 1000) -> pd.Series:
    """Normalise each row's energy to `tokens` output tokens with the physical
    model (same row's TTFT and throughput) so that rows of different length
    categories become comparable over time."""
    num = df["ttft"] + tokens / df["tps"]
    den = df["ttft"] + df["tokens"] / df["tps"]
    return df["energy_combined"] * num / den


def general_quality(scores: pd.DataFrame) -> pd.Series:
    return scores[[t for t in C.TASKS]].mean(axis=1)


def build_insights(cat: pd.DataFrame, scores: pd.DataFrame, bench_obs: pd.DataFrame) -> dict:
    eligible = cat[cat["n_obs_bench"] >= C.MIN_OBSERVED_BENCHMARKS].copy()
    e1k = pd.Series({m: impacts(r, 1000)["energy_wh"] for m, r in cat.iterrows()})
    gq = general_quality(scores)
    out: dict = {}

    ee = e1k.loc[eligible.index]
    out["spread"] = {"min_model": ee.idxmin(), "min_wh": float(ee.min()),
                     "max_model": ee.idxmax(), "max_wh": float(ee.max()),
                     "factor": float(ee.max() / ee.min()), "median_wh": float(ee.median()),
                     "n_models": int(len(ee))}

    fam = {}
    for name, members in REASONING_FAMILIES.items():
        rows = []
        for m in members:
            if m in cat.index:
                im = impacts(cat.loc[m], 1000)
                rows.append({"model": m, "energy_wh": im["energy_wh"],
                             "fixed_share": im["fixed_share"], "ttft_s": im["ttft_s"],
                             "quality": float(gq.get(m, np.nan))})
        if len(rows) >= 2:
            lo, hi = rows[0], rows[-1]
            fam[name] = {"variants": rows,
                         "energy_factor": hi["energy_wh"] / lo["energy_wh"],
                         "quality_gain_pts": hi["quality"] - lo["quality"]}
    out["reasoning_tax"] = fam

    pairs = []
    for a, b, label in HOST_PAIRS:
        if a in cat.index and b in cat.index:
            ea, eb = e1k[a], e1k[b]
            same_q = bool(np.allclose(bench_obs.loc[a].fillna(-1), bench_obs.loc[b].fillna(-1)))
            pairs.append({"a": a, "b": b, "label": label, "energy_a": float(ea), "energy_b": float(eb),
                          "host_a": cat.loc[a, "host"], "host_b": cat.loc[b, "host"],
                          "factor": float(max(ea, eb) / min(ea, eb)),
                          "carbon_a": float(ea * cat.loc[a, "carbon_per_wh"]),
                          "carbon_b": float(eb * cat.loc[b, "carbon_per_wh"]),
                          "identical_benchmarks": same_q})
    out["host_effect"] = pairs

    hosts = cat.groupby("host").agg(carbon_per_wh=("carbon_per_wh", "median"),
                                    water_per_wh=("water_per_wh", "median"),
                                    n_models=("company", "size"))
    out["hosts"] = hosts.reset_index().to_dict("records")

    fs = pd.Series({m: impacts(r, 1000)["fixed_share"] for m, r in eligible.iterrows()})
    by_reason = eligible.assign(fixed_share=fs, e=ee).groupby(
        eligible["reasoning"].isin(["reasoning", "high", "medium", "low", "implicit"]))
    out["fixed_share"] = {
        "reasoning_median": float(by_reason.get_group(True)["fixed_share"].median()),
        "non_reasoning_median": float(by_reason.get_group(False)["fixed_share"].median()),
        "reasoning_energy_median": float(by_reason.get_group(True)["e"].median()),
        "non_reasoning_energy_median": float(by_reason.get_group(False)["e"].median()),
    }

    # catalogue scatter (energy @1000 tokens vs general quality)
    out["scatter"] = [{"model": m, "energy_wh": float(e1k[m]), "quality": float(gq[m]),
                       "company": cat.loc[m, "company"], "host": cat.loc[m, "host"],
                       "reasoning": cat.loc[m, "reasoning"], "size": cat.loc[m, "size"]}
                      for m in eligible.index if m in gq.index and not np.isnan(gq[m])]
    return out


def build_trends(df: pd.DataFrame, bench_obs: pd.DataFrame) -> dict:
    d = df.dropna(subset=["tps", "ttft"]).copy()
    d["e1k"] = energy_at(d, 1000)
    d["week"] = d["date"].dt.to_period("W").dt.start_time
    wk = d.groupby(["week", C.C_MODEL])["e1k"].median().reset_index()
    per_model = {m: {"weeks": [str(w.date()) for w in g["week"]],
                     "energy_wh": [round(float(v), 4) for v in g["e1k"]]}
                 for m, g in wk.groupby(C.C_MODEL)}
    cat_med = wk.groupby("week")["e1k"].agg(["median", "size"]).reset_index()

    # cheapest model reaching an *absolute* benchmark level, month by month
    d["month"] = d["date"].dt.to_period("M").dt.start_time
    mm = d.groupby(["month", C.C_MODEL])["e1k"].median().reset_index()
    gpqa = bench_obs["gpqa"]
    frontier = {}
    for thr in (70, 80):
        ok = gpqa[gpqa >= thr].index
        f = mm[mm[C.C_MODEL].isin(ok)].sort_values("e1k").groupby("month").first().reset_index()
        frontier[f"gpqa_{thr}"] = {"months": [str(x.date()) for x in f["month"]],
                                   "energy_wh": [round(float(v), 4) for v in f["e1k"]],
                                   "model": f[C.C_MODEL].tolist()}

    # day-to-day volatility of each model's footprint (last 90 days)
    recent = d[d["date"] > d["date"].max() - pd.Timedelta(days=90)]
    daily = recent.groupby([C.C_MODEL, "date"])["e1k"].median()
    cv = daily.groupby(level=0).agg(lambda s: s.std() / s.mean()).dropna()
    return {
        "per_model_weekly": per_model,
        "catalogue_weekly": {"weeks": [str(w.date()) for w in cat_med["week"]],
                             "median_wh": [round(float(v), 4) for v in cat_med["median"]],
                             "n_obs": cat_med["size"].astype(int).tolist()},
        "frontier": frontier,
        "volatility_cv": {"median": float(cv.median()), "p90": float(cv.quantile(0.9)),
                          "max_model": cv.idxmax(), "max": float(cv.max())},
        "models_per_month": d.groupby("month")[C.C_MODEL].nunique().rename(
            lambda x: str(x.date())).to_dict(),
    }
