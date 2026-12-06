"""Load and clean master_environmental_dataset.csv.

The raw file is never modified. Every cleaning step is justified in
docs/03_analyse_dataset.md and summarised in the data-quality report produced
by `quality_report()`.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from . import config as C

# Equivalence factors derived from the dataset's own equivalence columns
# (equiv_1B / total_1B is constant across all 59 921 rows, std < 1e-10).
EQUIV = {
    "car_years": {"per": "carbon_t", "factor": 4.6,
                  "label": "voitures thermiques pendant 1 an"},
    "pools": {"per": "water_kl", "factor": 2500.0,
              "label": "piscines olympiques"},
    "people_water": {"per": "water_kl", "factor": 1.2,
                     "label": "personnes (eau potable annuelle)"},
}

_PCT_RE = re.compile(r"%")


def _to_num(s: pd.Series) -> pd.Series:
    """Parse '85%', '1,079', '−11' (unicode minus) and '--' into floats."""
    if s.dtype.kind in "fi":
        return s.astype(float)
    t = (s.astype("string")
         .str.replace("%", "", regex=False)
         .str.replace(",", "", regex=False)
         .str.replace("−", "-", regex=False)
         .str.strip())
    t = t.mask(t.isin(["--", "", "nan", "NaN"]))
    return pd.to_numeric(t, errors="coerce").astype("float64")


def _ctx_tokens(s: pd.Series) -> pd.Series:
    def conv(v):
        if not isinstance(v, str):
            return np.nan
        v = v.strip().lower()
        if v.endswith("m"):
            return float(v[:-1]) * 1_000_000
        if v.endswith("k"):
            return float(v[:-1]) * 1_000
        return pd.to_numeric(v, errors="coerce")
    return s.map(conv)


REASONING_PAT = re.compile(
    r"\((high|medium|low)\)|reasoning|thinking|\bo1\b|\bo3\b|\bo4|\br1\b|speciale",
    re.I)


def reasoning_mode(model: str) -> str:
    """Classify the reasoning regime from the model name (data-derived naming)."""
    m = model.lower()
    if "(minimal)" in m:
        return "minimal"
    if REASONING_PAT.search(model):
        for lvl in ("high", "medium", "low"):
            if f"({lvl})" in m:
                return lvl
        return "reasoning"
    return "none"


def load_raw() -> pd.DataFrame:
    return pd.read_csv(C.RAW_CSV, low_memory=False)


def clean(raw: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    """Return (clean dataframe, log of what was done)."""
    df = load_raw() if raw is None else raw.copy()
    log: dict = {"raw_rows": int(len(df)), "raw_cols": int(df.shape[1])}

    df["date"] = pd.to_datetime(df[C.C_DATE], format="%m/%d/%Y")

    # numeric parsing of string-typed numeric columns
    for key, col in C.BENCHMARKS.items():
        df[key] = _to_num(df[col])
    for col in ["MedianTokens/s", "P5Tokens/s", "P25Tokens/s", "P75Tokens/s", "P95Tokens/s"]:
        df[col] = _to_num(df[col])
    df["tps"] = df[C.C_TPS]
    df["ttft"] = df[C.C_TTFT].astype(float)
    df["aaii"] = df[C.C_AAII].astype(float)
    df["ctx_tokens"] = _ctx_tokens(df[C.C_CTX])
    df["tokens"] = df[C.C_TOKENS].astype(int)
    df["reasoning"] = df[C.C_MODEL].map(reasoning_mode)

    df = df.copy()  # de-fragment before adding more columns
    # friendly impact columns
    for q in C.IMPACT:
        for scen in ("Combined", "Min", "Max"):
            df[f"{q}_{scen.lower()}"] = df[C.impact_col("Mean", scen, q)]
        df[f"{q}_std"] = df[C.impact_col("Std", "Combined", q)]

    # 1) rows without impact values (5 rows): cannot be used for impact stats
    no_imp = df["energy_combined"].isna()
    log["rows_missing_impact"] = int(no_imp.sum())
    df = df[~no_imp].copy()

    # 2) duplicate keys (date x model x length): repeated same-day measurements
    #    (DeepSeek V3/R1 on the DeepSeek host). Averaged so that a model is not
    #    double-weighted; information is kept, not discarded.
    key = ["date", C.C_MODEL, "tokens"]
    dup = df.duplicated(key, keep=False)
    log["duplicate_key_rows"] = int(dup.sum())
    log["duplicate_key_models"] = sorted(df.loc[dup, C.C_MODEL].unique().tolist())
    df = df.copy()
    if dup.any():
        num_cols = df.select_dtypes("number").columns
        first_cols = [c for c in df.columns if c not in num_cols and c not in key]
        agg = {c: "mean" for c in num_cols if c not in key}
        agg.update({c: "first" for c in first_cols})
        df = df.groupby(key, as_index=False, sort=False).agg(agg)
    log["clean_rows"] = int(len(df))
    return df.reset_index(drop=True), log


def quality_report(raw: pd.DataFrame) -> dict:
    """Facts about the raw file found during EDA (all computed, none asserted)."""
    r: dict = {}
    r["shape"] = list(raw.shape)
    r["exact_duplicate_rows"] = int(raw.duplicated().sum())
    r["key_duplicate_rows"] = int(raw.duplicated([C.C_DATE, C.C_MODEL, C.C_LENGTH]).sum())
    r["n_dates"] = int(raw[C.C_DATE].nunique())
    r["n_models"] = int(raw[C.C_MODEL].nunique())
    r["n_api_ids"] = int(raw[C.C_API].nunique())
    r["n_companies"] = int(raw[C.C_COMPANY].nunique())
    r["missing_pct"] = {c: round(float(raw[c].isna().mean() * 100), 1)
                       for c in [C.C_AAII, *C.BENCHMARKS.values(), "Chatbot Arena"]}
    r["chatbot_arena_values"] = raw["Chatbot Arena"].dropna().unique().tolist()

    E = raw[C.impact_col("Mean", "Combined", "energy")]
    Cc = raw[C.impact_col("Mean", "Combined", "carbon")]
    Ws = raw["Mean Combined Water (Site, mL)"]
    r["energy_range_wh"] = [float(E.min()), float(E.max())]
    r["energy_spread_factor"] = float(E.max() / E.min())

    # Deterministic relations (verified, max abs relative error)
    rel = lambda a, b: float(np.nanmax(np.abs(a / b - 1)))
    r["check_carbon_eq_energy_x_cif"] = rel(Cc / E, raw["CIF"])
    r["check_site_water_eq_energy_x_wue_over_pue"] = rel(Ws / E, raw["WUE (Site)"] / raw["PUE"])
    r["check_combined_eq_mean_of_min_max"] = rel(
        E, (raw[C.impact_col("Mean", "Min", "energy")] + raw[C.impact_col("Mean", "Max", "energy")]) / 2)
    r["check_1B_eq_mean_x_1000"] = rel(raw["Energy Consumption of 1 Billion Prompts (MWh)"], E * 1000)

    # Projection-column inconsistency: 100B should be 100x the 1B column
    for base in ["Energy Consumption of {} Billion Prompts (MWh)",
                 "Household Energy Equiv. – {}B Prompts (MWh)",
                 "University Energy Equiv. – {}B Prompts (MWh)",
                 "Carbon Emissions of {} Billion Prompts (TonsCO2e)",
                 "Water Consumption of {} Billion Prompts (Kiloliter)"]:
        ratio = raw[base.format(100)] / raw[base.format(1)]
        r.setdefault("projection_100B_over_1B", {})[base.format("N")] = {
            "share_rows_not_100x": round(float((np.abs(ratio - 100) > 0.01).mean() * 100), 1),
            "min_ratio": round(float(ratio.min()), 3),
        }
    atl = raw["Atlantic Flight Equiv. – 1B Prompts (TonsCO2e)"] / raw["Carbon Emissions of 1 Billion Prompts (TonsCO2e)"]
    r["atlantic_flight_factor_range"] = [float(1 / atl.max()), float(1 / atl.min())]

    # Physical energy model check: E ~ (TTFT + L/TPS) * P * PUE
    tps = _to_num(raw["MedianTokens/s"])
    t_h = (raw[C.C_TOKENS] / tps + raw[C.C_TTFT]) / 3600
    p_comb = (raw["GPUs Power Draw"] * (raw["Max GPU Power Utilization"] + raw["Min GPU Power Utilization"]) / 2
              + raw["Non-GPUs Power Draw"] * raw["Non-GPU Power Utilization"])
    ratio = E / (t_h * p_comb * raw["PUE"] * 1000)
    r["physical_formula_ratio"] = {k: round(float(v), 4) for k, v in ratio.describe()[["mean", "50%", "std"]].items()}
    lr = np.log(E) - np.log(t_h * p_comb * raw["PUE"] * 1000)
    ok = np.isfinite(lr)
    le = np.log(E[ok])
    r["physical_formula_r2_log"] = float(1 - (lr[ok] - lr[ok].mean()).var() / le.var())

    # AAII rescaling (index version change)
    d = pd.to_datetime(raw[C.C_DATE], format="%m/%d/%Y")
    s = raw.assign(d=d).groupby([C.C_MODEL, "d"])[C.C_AAII].first().reset_index()
    s["chg"] = s.groupby(C.C_MODEL)[C.C_AAII].diff().fillna(0) != 0
    top = s[s.chg].groupby("d").size().sort_values(ascending=False).head(3)
    r["aaii_rescale_dates"] = {str(k.date()): int(v) for k, v in top.items()}
    r["ttft_equals_first_chunk_pct"] = round(float((raw[C.C_TTFT] == raw["MedianFirst Chunk (s)"]).mean() * 100), 1)
    # The spec says infrastructure params are constant per host: verify.
    r["infra_unique_values_per_host"] = {
        h: {c: int(g[c].nunique()) for c in ["CIF", "PUE", "GPUs Power Draw", "Max GPU Power Utilization"]}
        for h, g in raw.groupby(C.C_HOST)}
    cif_change = raw.assign(d=d).groupby([C.C_HOST, "CIF"])["d"].min()
    r["cif_change_dates"] = {f"{h} -> {cif}": str(v.date()) for (h, cif), v in cif_change.items()}
    return r
