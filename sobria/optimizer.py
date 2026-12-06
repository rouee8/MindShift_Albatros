"""Fleet optimisation for organisations.

Given a monthly workload (requests per task, output length, quality floor,
latency limit), choose which model serves each workload line so that total
impact is minimal, under a *limit on the number of distinct models* (an
organisation does not want to integrate 15 providers). This is a small
mixed-integer linear program solved exactly with scipy's HiGHS solver:

    min  sum_w sum_m  N_w * c_{w,m} * x_{w,m}
    s.t. sum_m x_{w,m} = 1                  (each workload served once)
         x_{w,m} <= y_m                     (only use selected models)
         sum_m y_m <= K                     (at most K models)
         x_{w,m} = 0 if m violates the quality / latency constraint of w
         x, y binary
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp

from . import config as C
from .router import OBJECTIVES, candidates, equivalences

PRESETS = {
    "startup": {
        "label": "Startup SaaS (assistant produit + équipe tech)",
        "lines": [
            {"task": "code", "requests": 400_000, "tokens": 1000, "min_rel_quality": 0.9},
            {"task": "writing", "requests": 900_000, "tokens": 300, "min_rel_quality": 0.85},
            {"task": "factual", "requests": 600_000, "tokens": 300, "min_rel_quality": 0.85},
            {"task": "agent", "requests": 150_000, "tokens": 1000, "min_rel_quality": 0.9},
        ],
    },
    "university": {
        "label": "Université (étudiants & chercheurs)",
        "lines": [
            {"task": "writing", "requests": 1_500_000, "tokens": 300, "min_rel_quality": 0.85},
            {"task": "science", "requests": 300_000, "tokens": 1000, "min_rel_quality": 0.9},
            {"task": "math", "requests": 250_000, "tokens": 1000, "min_rel_quality": 0.9},
            {"task": "code", "requests": 400_000, "tokens": 1000, "min_rel_quality": 0.9},
            {"task": "longdoc", "requests": 200_000, "tokens": 1000, "min_rel_quality": 0.9},
        ],
    },
    "support": {
        "label": "Service client multicanal",
        "lines": [
            {"task": "factual", "requests": 3_000_000, "tokens": 300, "min_rel_quality": 0.8, "max_ttft": 3},
            {"task": "writing", "requests": 2_000_000, "tokens": 300, "min_rel_quality": 0.6, "max_ttft": 3},
            {"task": "longdoc", "requests": 500_000, "tokens": 1000, "min_rel_quality": 0.9},
        ],
    },
}


def optimise(cat: pd.DataFrame, scores: pd.DataFrame, lines: list[dict],
             max_models: int = 3, objective: str = "energy",
             baseline: str = C.DEFAULT_BASELINE_MODEL,
             hosts: list[str] | None = None, growth_monthly: float = 0.05,
             include_imputed: bool = False) -> dict:
    cost_col = OBJECTIVES[objective]
    W = len(lines)
    tabs = []
    for ln in lines:
        c = candidates(cat, scores, ln["task"], ln["tokens"], include_imputed)
        c["ok"] = c["rel_quality"] >= ln.get("min_rel_quality", 0.9) - 1e-9
        if ln.get("max_ttft"):
            c["ok"] &= c["ttft_s"] <= ln["max_ttft"]
        if hosts:
            c["ok"] &= c["host"].isin(hosts)
        tabs.append(c)
    models = sorted(set().union(*[t.index for t in tabs]))
    M = len(models)
    midx = {m: i for i, m in enumerate(models)}

    # decision vector: x (W*M) then y (M)
    n = W * M + M
    cvec = np.zeros(n)
    ub = np.zeros(n)
    for w, (ln, t) in enumerate(zip(lines, tabs)):
        for m, r in t.iterrows():
            j = w * M + midx[m]
            cvec[j] = ln["requests"] * r[cost_col]
            ub[j] = 1.0 if r["ok"] else 0.0
    ub[W * M:] = 1.0
    cons = []
    A = np.zeros((W, n))
    for w in range(W):
        A[w, w * M:(w + 1) * M] = 1
    cons.append(LinearConstraint(A, 1, 1))
    B = np.zeros((W * M, n))
    for w in range(W):
        for i in range(M):
            B[w * M + i, w * M + i] = 1
            B[w * M + i, W * M + i] = -1
    cons.append(LinearConstraint(B, -np.inf, 0))
    K = np.zeros((1, n))
    K[0, W * M:] = 1
    cons.append(LinearConstraint(K, 0, max_models))
    # tiny penalty on y to avoid selecting unused models
    cvec[W * M:] = 1e-9
    res = milp(cvec, constraints=cons, integrality=np.ones(n),
               bounds=Bounds(np.zeros(n), ub), options={"time_limit": 10})
    if not res.success or res.x is None:
        infeasible = [ln["task"] for ln, t in zip(lines, tabs) if not t["ok"].any()]
        return {"status": "infeasible", "message":
                "Contraintes impossibles à satisfaire" +
                (f" (aucun modèle valide pour : {', '.join(infeasible)})" if infeasible
                 else f" avec au plus {max_models} modèle(s) : augmentez ce nombre."),
                "infeasible_tasks": infeasible}

    x = res.x[:W * M].reshape(W, M).round()
    alloc, tot = [], {"opt": dict.fromkeys(OBJECTIVES, 0.0), "base": dict.fromkeys(OBJECTIVES, 0.0),
                      "quality": dict.fromkeys(OBJECTIVES, 0.0), "best_q": dict.fromkeys(OBJECTIVES, 0.0)}
    q_opt = q_base = q_bestq = n_tot = 0.0
    e_min = e_max = b_min = b_max = 0.0
    for w, (ln, t) in enumerate(zip(lines, tabs)):
        m = models[int(np.argmax(x[w]))]
        r = t.loc[m]
        N = ln["requests"]
        bq = t["quality"].idxmax()
        if baseline in t.index:
            b = t.loc[baseline]
        else:
            from .catalog import impacts
            b = pd.Series({**impacts(cat.loc[baseline], ln["tokens"]),
                           "rel_quality": float(scores.loc[baseline, ln["task"]] / t["quality"].max())})
        for q, col in OBJECTIVES.items():
            tot["opt"][q] += N * r[col]
            tot["base"][q] += N * b[col]
            tot["best_q"][q] += N * t.loc[bq, col]
        e_min += N * r["energy_min_wh"]; e_max += N * r["energy_max_wh"]
        b_min += N * b["energy_min_wh"]; b_max += N * b["energy_max_wh"]
        q_opt += N * r["rel_quality"]; q_base += N * b["rel_quality"]; q_bestq += N
        n_tot += N
        alloc.append({**ln, "task_label": C.TASKS[ln["task"]]["label"], "model": m,
                      "company": r["company"], "host": r["host"],
                      "energy_wh_per_req": float(r["energy_wh"]),
                      "baseline_energy_wh_per_req": float(b["energy_wh"]),
                      "rel_quality": float(r["rel_quality"]),
                      "energy_kwh_month": float(N * r["energy_wh"] / 1000),
                      "baseline_kwh_month": float(N * b["energy_wh"] / 1000),
                      "best_quality_model": bq})

    def pct(a, b):
        return (1 - a / b) * 100 if b else 0.0

    months = np.arange(12)
    growth = (1 + growth_monthly) ** months
    proj = {
        "months": [int(m) + 1 for m in months],
        "baseline_mwh": (tot["base"]["energy"] * growth / 1e6).tolist(),
        "optimised_mwh": (tot["opt"]["energy"] * growth / 1e6).tolist(),
    }
    annual = {q: (tot["base"][q] - tot["opt"][q]) * growth.sum() for q in OBJECTIVES}
    return {
        "status": "ok", "objective": objective, "max_models": max_models,
        "models_used": sorted({a["model"] for a in alloc}),
        "allocation": alloc, "requests_month": n_tot,
        "totals_month": {
            "optimised": tot["opt"], "baseline": tot["base"], "best_quality_per_task": tot["best_q"],
        },
        "savings_pct": {q: pct(tot["opt"][q], tot["base"][q]) for q in OBJECTIVES},
        "savings_pct_vs_best_quality": {q: pct(tot["opt"][q], tot["best_q"][q]) for q in OBJECTIVES},
        "savings_pct_energy_range": [pct(e_min, b_min), pct(e_max, b_max)],
        "quality_retention": {"optimised": q_opt / n_tot, "baseline": q_base / n_tot},
        "baseline_model": baseline,
        "projection": proj,
        "annual_savings": annual,
        "annual_equivalences": equivalences(annual["energy"], annual["carbon"], annual["water"]),
        "solver": {"name": "HiGHS (scipy.optimize.milp)", "n_vars": int(n),
                   "objective_value": float(res.fun)},
    }
