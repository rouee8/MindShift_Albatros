"""Model catalogue + physical per-request impact model.

Key finding of the EDA: per-request energy in the dataset follows
    E  ~=  (TTFT + L / TPS) x P_server x PUE
i.e. *time spent on the GPU* x *power*. Carbon = E x CIF and water = E x
(WUE_site / PUE + WUE_source) exactly. We therefore model each model with
three interpretable parameters, estimated from a recent window:

    ttft   median time before the first answer token (includes "thinking")
    tps    median generation throughput (tokens / s)
    w      effective energy intensity (Wh per second of service)

    E(L) = w x (ttft + L / tps)              (Wh, any output length L)

The split between `w*ttft` (fixed cost: thinking/latency) and `w*L/tps`
(marginal cost per generated token) is what makes the "reasoning tax" visible.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import config as C


@dataclass
class ImpactModel:
    ttft: float
    tps: float
    w: float            # Wh per second
    carbon_per_wh: float  # gCO2e per Wh  (= CIF)
    water_per_wh: float   # mL per Wh
    min_f: float        # E_min / E_combined
    max_f: float        # E_max / E_combined
    rel_std: float      # Std / Mean (Monte-Carlo uncertainty in the dataset)

    def energy(self, tokens: float) -> float:
        return self.w * (self.ttft + tokens / self.tps)

    def fixed_energy(self) -> float:
        return self.w * self.ttft

    def per_token_energy(self) -> float:
        return self.w / self.tps


def fit_impact(rows: pd.DataFrame) -> ImpactModel:
    """Estimate the impact model of one model from its rows (robust medians)."""
    t = rows["ttft"] + rows["tokens"] / rows["tps"]
    w = (rows["energy_combined"] / t).median()
    return ImpactModel(
        ttft=float(rows["ttft"].median()),
        tps=float(rows["tps"].median()),
        w=float(w),
        carbon_per_wh=float((rows["carbon_combined"] / rows["energy_combined"]).median()),
        water_per_wh=float((rows["water_combined"] / rows["energy_combined"]).median()),
        min_f=float((rows["energy_min"] / rows["energy_combined"]).median()),
        max_f=float((rows["energy_max"] / rows["energy_combined"]).median()),
        rel_std=float((rows["energy_std"] / rows["energy_combined"]).median()),
    )


def window(df: pd.DataFrame, end: pd.Timestamp | None = None,
           days: int = C.CATALOG_WINDOW_DAYS) -> pd.DataFrame:
    end = df["date"].max() if end is None else end
    return df[(df["date"] > end - pd.Timedelta(days=days)) & (df["date"] <= end)]


def build_catalog(df: pd.DataFrame, end: pd.Timestamp | None = None,
                  days: int = C.CATALOG_WINDOW_DAYS) -> pd.DataFrame:
    """One row per model available in the window, with its impact model."""
    w = window(df, end, days)
    out = []
    for model, g in w.groupby(C.C_MODEL):
        g = g.dropna(subset=["tps", "ttft", "energy_combined"])
        if len(g) < 3:
            continue
        im = fit_impact(g)
        last = g.sort_values("date").iloc[-1]
        rec = {
            "model": model,
            "company": last[C.C_COMPANY], "size": last[C.C_SIZE],
            "host": last[C.C_HOST], "hardware": last[C.C_HW],
            "api_id": last[C.C_API], "ctx_tokens": last["ctx_tokens"],
            # name-based regime; a model with no reasoning keyword but a long
            # time-to-first-token (>= 5 s) is "thinking" implicitly (data-derived)
            "reasoning": ("implicit" if last["reasoning"] == "none" and im.ttft >= 5
                          else last["reasoning"]),
            "n_rows": int(len(g)), "last_seen": str(last["date"].date()),
            **{k: getattr(im, k) for k in im.__dataclass_fields__},
            "fixed_wh": im.fixed_energy(),
            "wh_per_1k_tokens": im.per_token_energy() * 1000,
        }
        for L in (300, 1000, 1500, 2000):
            obs = g.loc[g["tokens"] == L, "energy_combined"]
            rec[f"obs_energy_{L}"] = float(obs.median()) if len(obs) else np.nan
        out.append(rec)
    return pd.DataFrame(out).set_index("model").sort_index()


def impact_model_of(row: pd.Series) -> ImpactModel:
    return ImpactModel(**{k: float(row[k]) for k in ImpactModel.__dataclass_fields__})


OBS_LENGTHS = (300, 1000, 1500, 2000)


def hybrid_energy(row: pd.Series, tokens: float) -> float:
    """Physical model calibrated on recent measurements.

    At each output length measured in the window, the correction factor
    obs/physical is known; it is linearly interpolated in between (and held
    constant outside). Result: equals the measurement where one exists, and
    follows the physical shape (fixed + per-token cost) elsewhere.
    Validated in evaluation.eval_impact_model (out-of-time + unseen lengths)."""
    im = impact_model_of(row)
    pts = [(L, row.get(f"obs_energy_{L}")) for L in OBS_LENGTHS]
    pts = [(L, v / im.energy(L)) for L, v in pts if v is not None and not pd.isna(v) and v > 0]
    if not pts:
        return im.energy(tokens)
    Ls, cs = zip(*pts)
    if len(Ls) == 1 or tokens < Ls[0] or tokens > Ls[-1]:
        # outside the measured range: the measured correction is only trusted
        # half-way (geometric shrinkage towards the pure physical model)
        c = cs[0] if tokens < Ls[0] else cs[-1]
        return im.energy(tokens) * float(np.sqrt(c))
    return im.energy(tokens) * float(np.interp(tokens, Ls, cs))


def impacts(row: pd.Series, tokens: float) -> dict:
    """Per-request impact for a catalogue row at `tokens` output tokens."""
    im = impact_model_of(row)
    e = hybrid_energy(row, tokens)
    return {
        "energy_wh": e,
        "carbon_g": e * im.carbon_per_wh,
        "water_ml": e * im.water_per_wh,
        "energy_min_wh": e * im.min_f,
        "energy_max_wh": e * im.max_f,
        "energy_std_wh": e * im.rel_std,
        "fixed_share": im.fixed_energy() / im.energy(tokens),
        "latency_s": im.ttft + tokens / im.tps,
        "ttft_s": im.ttft,
    }
