"""Honest evaluation of every component, on data not used to make decisions.

A. Impact model    : out-of-time error + generalisation to unseen output lengths
B. Imputation      : masked-entry cross-validation (see quality.evaluate_imputers)
C. Routing policy  : out-of-time backtest. Decisions are taken with the data
                     available at date t (catalogue window + benchmarks known at
                     t) and scored on what *actually happened* in (t, t+30 days].
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C
from . import quality as Q
from .catalog import build_catalog, fit_impact, hybrid_energy, window
from .insights import energy_at
from .router import candidates, quality_price_curve, recommend

# Reference workload mix used for the backtest (share of requests per task).
REFERENCE_MIX = {"writing": 0.30, "code": 0.20, "factual": 0.15, "longdoc": 0.10,
                 "science": 0.08, "agent": 0.07, "math": 0.05, "business": 0.05}


def _ape(pred, true):
    return np.abs(pred - true) / true * 100


# ------------------------------------------------------------------ A
def eval_impact_model(df: pd.DataFrame, start="2026-03-15", step_days=30, horizon=30) -> dict:
    end_all = df["date"].max()
    dates = pd.date_range(start, end_all - pd.Timedelta(days=horizon), freq=f"{step_days}D")
    rows = []
    for t in dates:
        cat = build_catalog(df, t)
        test = df[(df["date"] > t) & (df["date"] <= t + pd.Timedelta(days=horizon))]
        train = window(df, t)
        med = train.groupby([C.C_MODEL, "tokens"])["energy_combined"].median()
        per_tok = (train["energy_combined"] / train["tokens"]).groupby(train[C.C_MODEL]).median()
        test = test[test[C.C_MODEL].isin(cat.index)]
        c = cat.loc[test[C.C_MODEL]]
        phys = c["w"].to_numpy() * (c["ttft"].to_numpy() + test["tokens"].to_numpy() / c["tps"].to_numpy())
        key = list(zip(test[C.C_MODEL], test["tokens"]))
        naive = np.array([med.get(k, np.nan) for k in key])
        prop = per_tok.reindex(test[C.C_MODEL]).to_numpy() * test["tokens"].to_numpy()
        hyb = np.array([hybrid_energy(cat.loc[m], L) for m, L in key])
        rows.append(pd.DataFrame({"t": t, "true": test["energy_combined"].to_numpy(),
                                  "phys": phys, "naive": naive, "prop": prop, "hybrid": hyb}))
    R = pd.concat(rows)
    both = R.dropna()
    out_time = {
        "protocol": f"{len(dates)} dates de décision (tous les {step_days} j depuis {start}), "
                    f"prévision des {horizon} jours suivants",
        "n_test_rows": int(len(R)),
        "physical_mape": float(_ape(R["phys"], R["true"]).mean()),
        "physical_median_ape": float(_ape(R["phys"], R["true"]).median()),
        "proportional_mape": float(_ape(R["prop"], R["true"]).mean()),
        "hybrid_mape": float(_ape(R["hybrid"], R["true"]).mean()),
        "hybrid_median_ape": float(_ape(R["hybrid"], R["true"]).median()),
        "common_subset_rows": int(len(both)),
        "common_physical_mape": float(_ape(both["phys"], both["true"]).mean()),
        "common_naive_lookup_mape": float(_ape(both["naive"], both["true"]).mean()),
        "common_hybrid_mape": float(_ape(both["hybrid"], both["true"]).mean()),
        "naive_coverage_pct": float(R["naive"].notna().mean() * 100),
    }

    # generalisation to an unseen output length (leave-one-length-out)
    w = window(df, None, 120)
    errs_p, errs_b, errs_h = [], [], []
    for m, g in w.groupby(C.C_MODEL):
        g = g.dropna(subset=["tps", "ttft"])
        Ls = sorted(g["tokens"].unique())
        if len(Ls) < 2:
            continue
        for L in Ls:
            tr, te = g[g["tokens"] != L], g[g["tokens"] == L]
            im = fit_impact(tr)
            pred = im.energy(L)
            prop = (tr["energy_combined"] / tr["tokens"]).median() * L
            truth = te["energy_combined"].median()
            row = pd.Series({**{k: getattr(im, k) for k in im.__dataclass_fields__},
                             **{f"obs_energy_{l}": tr.loc[tr["tokens"] == l, "energy_combined"].median()
                                for l in Ls if l != L}})
            errs_h.append(abs(hybrid_energy(row, L) - truth) / truth * 100)
            errs_p.append(abs(pred - truth) / truth * 100)
            errs_b.append(abs(prop - truth) / truth * 100)
    lolo = {"protocol": "Pour chaque modèle, une longueur de sortie est retirée ; l'énergie à cette "
                        "longueur est prédite à partir des autres (120 derniers jours)",
            "n_cases": len(errs_p),
            "physical_mape": float(np.mean(errs_p)), "physical_median_ape": float(np.median(errs_p)),
            "proportional_mape": float(np.mean(errs_b)), "proportional_median_ape": float(np.median(errs_b)),
            "hybrid_mape": float(np.mean(errs_h)), "hybrid_median_ape": float(np.median(errs_h))}
    return {"out_of_time": out_time, "unseen_length": lolo}


# ------------------------------------------------------------------ C
def _realised_energy(test: pd.DataFrame, model: str, tokens: float) -> float:
    """Energy actually recorded after the decision: rows at the same output
    length when they exist; otherwise rows of other lengths rescaled with the
    physical model (same row's TTFT and throughput)."""
    g = test[test[C.C_MODEL] == model].dropna(subset=["tps", "ttft"])
    if g.empty:
        return np.nan
    same = g[g["tokens"] == tokens]
    if len(same):
        return float(same["energy_combined"].mean())
    return float(energy_at(g, tokens).mean())


def backtest_routing(df: pd.DataFrame, min_rel_quality=0.9, start="2026-03-15",
                     step_days=30, horizon=30, baseline=C.DEFAULT_BASELINE_MODEL) -> dict:
    end_all = df["date"].max()
    dates = pd.date_range(start, end_all - pd.Timedelta(days=horizon), freq=f"{step_days}D")
    per_date = []
    for t in dates:
        bench = Q.benchmark_matrix(df, t)
        keep = bench.notna().sum(axis=1) >= C.MIN_OBSERVED_BENCHMARKS
        imp = Q.impute(bench[keep], "KNN (k=5)").reindex(bench.index)
        scores = Q.task_scores(bench, imp)
        cat = build_catalog(df, t)
        cat["n_obs_bench"] = bench.notna().sum(axis=1).reindex(cat.index).fillna(0).astype(int)
        test = df[(df["date"] > t) & (df["date"] <= t + pd.Timedelta(days=horizon))]
        tot = {"routed": 0.0, "baseline": 0.0, "best_q": 0.0, "oracle": 0.0}
        pred_routed = 0.0
        q_r = q_b = q_bq = 0.0
        ok = True
        choices = {}
        for task, share in REFERENCE_MIX.items():
            L = C.TASKS[task]["default_tokens"]
            r = recommend(cat, scores, task, L, min_rel_quality=min_rel_quality)
            if not r.get("recommended"):
                ok = False
                break
            rm, bq = r["recommended"]["model"], r["baseline"]["model"]
            cand = candidates(cat, scores, task, L)
            feas = cand[cand["rel_quality"] >= min_rel_quality - 1e-9]
            real = {m: _realised_energy(test, m, L) for m in feas.index}
            real = {m: v for m, v in real.items() if not np.isnan(v)}
            e_r = _realised_energy(test, rm, L)
            e_bq = _realised_energy(test, bq, L)
            e_b = _realised_energy(test, baseline, L)
            if any(np.isnan(x) for x in (e_r, e_bq, e_b)) or not real:
                ok = False
                break
            tot["routed"] += share * e_r
            tot["best_q"] += share * e_bq
            tot["baseline"] += share * e_b
            tot["oracle"] += share * min(real.values())
            pred_routed += share * r["recommended"]["energy_wh"]
            q_r += share * cand.loc[rm, "rel_quality"]
            q_bq += share * 1.0
            q_b += share * (cand.loc[baseline, "rel_quality"] if baseline in cand.index else np.nan)
            choices[task] = rm
        if not ok:
            continue
        per_date.append({
            "date": str(t.date()), "n_models": int(len(cat)),
            "routed_wh": tot["routed"], "baseline_wh": tot["baseline"],
            "best_quality_wh": tot["best_q"], "oracle_wh": tot["oracle"],
            "predicted_routed_wh": pred_routed,
            "savings_vs_baseline_pct": (1 - tot["routed"] / tot["baseline"]) * 100,
            "savings_vs_best_quality_pct": (1 - tot["routed"] / tot["best_q"]) * 100,
            "regret_vs_oracle_pct": (tot["routed"] / tot["oracle"] - 1) * 100,
            "quality_retention": q_r, "baseline_quality": q_b,
            "choices": choices,
        })
    P = pd.DataFrame(per_date)
    return {
        "protocol": (f"Décisions prises à chaque date t (catalogue = {C.CATALOG_WINDOW_DAYS} j avant t, "
                     f"benchmarks connus à t), évaluées sur la consommation réellement observée "
                     f"dans les {horizon} jours suivants. Seuil de qualité : {int(min_rel_quality*100)} % "
                     f"du meilleur modèle de chaque tâche. Mix de requêtes de référence : {REFERENCE_MIX}."),
        "baseline_model": baseline,
        "n_dates": int(len(P)),
        "mean_savings_vs_baseline_pct": float(P["savings_vs_baseline_pct"].mean()),
        "min_savings_vs_baseline_pct": float(P["savings_vs_baseline_pct"].min()),
        "mean_savings_vs_best_quality_pct": float(P["savings_vs_best_quality_pct"].mean()),
        "min_savings_vs_best_quality_pct": float(P["savings_vs_best_quality_pct"].min()),
        "mean_regret_vs_oracle_pct": float(P["regret_vs_oracle_pct"].mean()),
        "mean_quality_retention": float(P["quality_retention"].mean()),
        "mean_prediction_error_pct": float((np.abs(P["predicted_routed_wh"] - P["routed_wh"]) / P["routed_wh"]).mean() * 100),
        "per_date": per_date,
    }


def workload_price_curve(cat, scores, thresholds=None) -> list[dict]:
    """Savings of the reference mix vs quality threshold (both reference policies)."""
    thresholds = thresholds or [0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0]
    out = []
    for th in thresholds:
        tot_r = tot_b = tot_bq = 0.0
        ok = True
        for task, share in REFERENCE_MIX.items():
            L = C.TASKS[task]["default_tokens"]
            r = recommend(cat, scores, task, L, min_rel_quality=th, baseline=C.DEFAULT_BASELINE_MODEL)
            if not r.get("recommended"):
                ok = False
                break
            r2 = recommend(cat, scores, task, L, min_rel_quality=th)
            tot_r += share * r["recommended"]["energy_wh"]
            tot_b += share * r["baseline"]["energy_wh"]
            tot_bq += share * r2["baseline"]["energy_wh"]
        if ok:
            out.append({"threshold": th, "routed_wh": tot_r,
                        "savings_vs_baseline_pct": (1 - tot_r / tot_b) * 100,
                        "savings_vs_best_quality_pct": (1 - tot_r / tot_bq) * 100})
    return out


def task_price_curves(cat, scores) -> dict:
    return {t: quality_price_curve(cat, scores, t, C.TASKS[t]["default_tokens"]) for t in C.TASKS}
