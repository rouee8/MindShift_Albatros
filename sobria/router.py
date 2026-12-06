"""Per-request routing: cheapest model (energy / carbon / water) that keeps the
quality the user needs for the task, compared with an explicit reference."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import config as C
from .catalog import impacts

OBJECTIVES = {"energy": "energy_wh", "carbon": "carbon_g", "water": "water_ml"}


def _phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def candidates(cat: pd.DataFrame, scores: pd.DataFrame, task: str, tokens: float,
               include_imputed: bool = False) -> pd.DataFrame:
    """All quality-eligible models with their per-request impacts for this task."""
    if task not in C.TASKS:
        raise ValueError(f"unknown task {task!r}")
    df = cat.join(scores[[task, f"{task}__imputed"]], how="inner")
    df = df[df["n_obs_bench"] >= C.MIN_OBSERVED_BENCHMARKS]
    if not include_imputed:
        df = df[df[f"{task}__imputed"] <= 0.5]
    rows = []
    for m, r in df.iterrows():
        rows.append({"model": m, "quality": float(r[task]),
                     "imputed_share": float(r[f"{task}__imputed"]),
                     "company": r["company"], "host": r["host"], "size": r["size"],
                     "reasoning": r["reasoning"], "hardware": r["hardware"],
                     **impacts(r, tokens)})
    out = pd.DataFrame(rows).set_index("model")
    out["rel_quality"] = out["quality"] / out["quality"].max()
    return out


def pareto_front(df: pd.DataFrame, cost: str) -> list[str]:
    """Models not dominated on (lower cost, higher quality)."""
    d = df.sort_values([cost, "quality"], ascending=[True, False])
    front, best_q = [], -np.inf
    for m, r in d.iterrows():
        if r["quality"] > best_q + 1e-9:
            front.append(m)
            best_q = r["quality"]
    return front


def recommend(cat: pd.DataFrame, scores: pd.DataFrame, task: str, tokens: float = 1000,
              min_rel_quality: float = 0.9, max_ttft: float | None = None,
              hosts: list[str] | None = None, companies: list[str] | None = None,
              objective: str = "energy", baseline: str = "best_quality",
              n_requests: float = 1_000_000, include_imputed: bool = False) -> dict:
    cost = OBJECTIVES[objective]
    cand = candidates(cat, scores, task, tokens, include_imputed)

    # --- reference policy (clearly defined) ---
    if baseline == "best_quality":
        base_name = cand["quality"].idxmax()
        base_label = "Modèle le plus performant sur cette tâche (choix « qualité maximale » par défaut)"
    else:
        if baseline not in cat.index:
            raise ValueError(f"unknown baseline model {baseline!r}")
        base_name = baseline
        base_label = f"Modèle de référence choisi : {baseline}"
    if base_name in cand.index:
        base = cand.loc[base_name]
    else:  # baseline exists but is not quality-eligible: still computable
        base = pd.Series({**impacts(cat.loc[base_name], tokens),
                          "quality": float(scores.loc[base_name, task]),
                          "rel_quality": float(scores.loc[base_name, task] / cand["quality"].max())})

    # --- feasibility ---
    feas = cand[cand["rel_quality"] >= min_rel_quality - 1e-9]
    if max_ttft is not None:
        feas = feas[feas["ttft_s"] <= max_ttft]
    if hosts:
        feas = feas[feas["host"].isin(hosts)]
    if companies:
        feas = feas[feas["company"].isin(companies)]

    front = pareto_front(cand, cost)
    result = {
        "task": task, "task_label": C.TASKS[task]["label"], "tokens": tokens,
        "objective": objective, "min_rel_quality": min_rel_quality,
        "baseline": {"model": base_name, "label": base_label,
                     **{k: _f(base[k]) for k in ("energy_wh", "carbon_g", "water_ml",
                                                  "energy_min_wh", "energy_max_wh",
                                                  "quality", "rel_quality", "ttft_s",
                                                  "latency_s")}},
        "n_candidates": int(len(cand)), "n_feasible": int(len(feas)),
        "pareto": front,
        "candidates": _records(cand.assign(feasible=cand.index.isin(feas.index),
                                           pareto=cand.index.isin(front))),
    }
    if feas.empty:
        result["recommended"] = None
        result["message"] = ("Aucun modèle ne satisfait toutes les contraintes : "
                             "assouplissez le seuil de qualité ou la latence.")
        return result

    best = feas.sort_values([cost, "quality"], ascending=[True, False]).iloc[0]
    rec_name = best.name
    sav = {}
    for q, col in OBJECTIVES.items():
        b, r = float(base[col]), float(best[col])
        sav[q] = {"per_request": b - r, "pct": (1 - r / b) * 100 if b > 0 else 0.0,
                  "at_scale": (b - r) * n_requests}
    # savings range under the dataset's Min / Max power scenarios
    sav["energy"]["pct_min_scenario"] = (1 - best["energy_min_wh"] / base["energy_min_wh"]) * 100
    sav["energy"]["pct_max_scenario"] = (1 - best["energy_max_wh"] / base["energy_max_wh"]) * 100
    # decision confidence: P(E_rec < E_base) under the dataset's per-request std
    sd = math.hypot(float(best["energy_std_wh"]), float(base["energy_std_wh"]))
    conf = _phi((float(base["energy_wh"]) - float(best["energy_wh"])) / sd) if sd > 0 else 1.0

    result.update({
        "recommended": {"model": rec_name, **{k: _f(best[k]) for k in (
            "energy_wh", "carbon_g", "water_ml", "energy_min_wh", "energy_max_wh",
            "energy_std_wh", "quality", "rel_quality", "ttft_s", "latency_s",
            "fixed_share", "imputed_share")},
            "company": best["company"], "host": best["host"], "reasoning": best["reasoning"]},
        "savings": sav, "decision_confidence": conf, "n_requests": n_requests,
        "same_as_baseline": rec_name == base_name,
        "alternatives": _records(feas.sort_values(cost).head(6)),
        "equivalences": equivalences(sav["energy"]["at_scale"], sav["carbon"]["at_scale"],
                                     sav["water"]["at_scale"]),
    })
    return result


def equivalences(energy_wh: float, carbon_g: float, water_ml: float) -> dict:
    """Concrete equivalences, factors derived from the dataset (see data.EQUIV)."""
    carbon_t = carbon_g / 1e6
    water_kl = water_ml / 1e6
    return {
        "energy_mwh": energy_wh / 1e6,
        "carbon_t": carbon_t,
        "water_m3": water_kl,
        "car_years": carbon_t / 4.6,
        "pools": water_kl / 2500.0,
        "people_water_years": water_kl / 1.2,
    }


def quality_price_curve(cat, scores, task, tokens, thresholds=None, objective="energy",
                        baseline="best_quality", **kw) -> list[dict]:
    """Savings vs quality threshold: the 'price of the last % of quality'."""
    thresholds = thresholds or [round(x, 2) for x in np.arange(0.70, 1.001, 0.025)]
    out = []
    for t in thresholds:
        r = recommend(cat, scores, task, tokens, min_rel_quality=t, objective=objective,
                      baseline=baseline, **kw)
        if r.get("recommended"):
            out.append({"threshold": t, "model": r["recommended"]["model"],
                        "savings_pct": r["savings"][objective]["pct"],
                        "impact": r["recommended"][OBJECTIVES[objective]]})
    return out


def _f(x):
    try:
        x = float(x)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return x


def _records(df: pd.DataFrame) -> list[dict]:
    recs = []
    for m, r in df.iterrows():
        d = {"model": m}
        for k, v in r.items():
            d[k] = v.item() if isinstance(v, np.generic) else (_f(v) if isinstance(v, float) else v)
        recs.append(d)
    return recs
