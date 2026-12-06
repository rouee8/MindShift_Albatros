"""FastAPI backend: serves the decision engine and the web app."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from . import config as C
from .catalog import impacts
from .engine import LoadedEngine
from .intake import classify
from .optimizer import PRESETS, optimise
from .router import quality_price_curve, recommend

WEB = C.ROOT / "web"


def _clean(o):
    """Make numpy / NaN values JSON-safe."""
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, np.generic):
        o = o.item()
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    return o


def ok(payload) -> JSONResponse:
    return JSONResponse(_clean(payload))


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


class RecommendIn(BaseModel):
    task: str = "code"
    tokens: float = Field(1000, ge=50, le=8000)
    min_rel_quality: float = Field(0.9, ge=0.3, le=1.0)
    max_ttft: float | None = None
    hosts: list[str] | None = None
    companies: list[str] | None = None
    objective: str = "energy"
    baseline: str = "best_quality"
    n_requests: float = Field(1_000_000, ge=1)
    include_imputed: bool = False

class LineIn(BaseModel):
    task: str
    requests: float = Field(ge=0)
    tokens: float = Field(1000, ge=50, le=8000)
    min_rel_quality: float = Field(0.9, ge=0.3, le=1.0)
    max_ttft: float | None = None

class OptimiseIn(BaseModel):
    lines: list[LineIn]
    max_models: int = Field(3, ge=1, le=20)
    objective: str = "energy"
    baseline: str = C.DEFAULT_BASELINE_MODEL
    hosts: list[str] | None = None
    growth_monthly: float = Field(0.05, ge=-0.5, le=1.0)

class ClassifyIn(BaseModel):
    prompt: str


def create_app() -> FastAPI:
    eng = LoadedEngine()
    app = FastAPI(title="SobrIA API", version=__version__)
    insights = _read(C.PROCESSED_DIR / "insights.json")
    trends = _read(C.PROCESSED_DIR / "trends.json")
    curves = _read(C.PROCESSED_DIR / "price_curves.json")

    @app.get("/api/meta")
    def meta():
        cat = eng.catalog
        elig = cat[cat["n_obs_bench"] >= C.MIN_OBSERVED_BENCHMARKS]
        return ok({
            "version": __version__, **eng.meta,
            "tasks": {k: {kk: v[kk] for kk in ("label", "desc", "icon", "default_tokens")} | {
                "benchmarks": [C.BENCH_LABELS[b] for b in v["weights"]],
                "weights": v["weights"]} for k, v in C.TASKS.items()},
            "models": sorted(cat.index.tolist()),
            "eligible_models": sorted(elig.index.tolist()),
            "hosts": sorted(cat["host"].unique().tolist()),
            "companies": sorted(cat["company"].unique().tolist()),
            "default_baseline": C.DEFAULT_BASELINE_MODEL,
            "presets": PRESETS,
            "min_observed_benchmarks": C.MIN_OBSERVED_BENCHMARKS,
        })

    @app.post("/api/recommend")
    def api_recommend(body: RecommendIn):
        try:
            r = recommend(eng.catalog, eng.scores, **body.model_dump())
        except ValueError as e:
            raise HTTPException(400, str(e))
        r["price_curve"] = quality_price_curve(
            eng.catalog, eng.scores, body.task, body.tokens, objective=body.objective,
            baseline=body.baseline, max_ttft=body.max_ttft, hosts=body.hosts,
            companies=body.companies, include_imputed=body.include_imputed)
        return ok(r)

    @app.post("/api/optimise")
    def api_optimise(body: OptimiseIn):
        if not body.lines:
            raise HTTPException(400, "Ajoutez au moins une ligne de charge.")
        for ln in body.lines:
            if ln.task not in C.TASKS:
                raise HTTPException(400, f"Tâche inconnue : {ln.task}")
        if body.baseline not in eng.catalog.index:
            raise HTTPException(400, f"Modèle de référence inconnu : {body.baseline}")
        d = body.model_dump()
        lines = [{k: v for k, v in ln.items() if v is not None} for ln in d.pop("lines")]
        return ok(optimise(eng.catalog, eng.scores, lines, **d))

    @app.post("/api/classify")
    def api_classify(body: ClassifyIn):
        return ok(classify(body.prompt))

    @app.get("/api/catalog")
    def api_catalog(tokens: float = 1000):
        rows = []
        for m, r in eng.catalog.iterrows():
            im = impacts(r, tokens)
            s = eng.scores.loc[m] if m in eng.scores.index else None
            rows.append({
                "model": m, "company": r["company"], "host": r["host"], "hardware": r["hardware"],
                "size": r["size"], "reasoning": r["reasoning"], "n_obs_bench": int(r["n_obs_bench"]),
                "eligible": bool(r["n_obs_bench"] >= C.MIN_OBSERVED_BENCHMARKS),
                "energy_wh": im["energy_wh"], "carbon_g": im["carbon_g"], "water_ml": im["water_ml"],
                "ttft_s": im["ttft_s"], "tps": r["tps"], "fixed_share": im["fixed_share"],
                "scores": {t: (None if s is None else s[t]) for t in C.TASKS},
                "imputed": {t: (None if s is None else s[f"{t}__imputed"]) for t in C.TASKS},
            })
        return ok({"tokens": tokens, "models": rows})

    @app.get("/api/insights")
    def api_insights():
        return ok({"insights": insights, "price_curves": curves,
                   "trends": {k: v for k, v in (trends or {}).items() if k != "per_model_weekly"}})

    @app.get("/api/trends/{model}")
    def api_trend(model: str):
        t = (trends or {}).get("per_model_weekly", {}).get(model)
        if t is None:
            raise HTTPException(404, "modèle inconnu")
        return ok(t)

    @app.get("/api/evaluation")
    def api_evaluation():
        R = C.REPORTS_DIR
        return ok({"impact_model": _read(R / "impact_model_eval.json"),
                   "imputation": _read(R / "imputation_eval.json"),
                   "backtest": _read(R / "routing_backtest.json"),
                   "data_quality": _read(R / "data_quality.json")})

    @app.get("/api/health")
    def health():
        return {"status": "ok", "models": int(len(eng.catalog))}

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    @app.get("/")
    def index():
        return FileResponse(WEB / "index.html")

    return app
