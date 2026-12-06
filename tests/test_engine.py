"""Tests: data cleaning, impact model, router, optimiser, API.

Run:  python -m pytest -q
(The artefacts in data/processed must exist: `python pipeline/build.py --fast`.)
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from sobria import config as C
from sobria.catalog import ImpactModel, hybrid_energy, impacts
from sobria.data import _to_num, reasoning_mode
from sobria.engine import LoadedEngine
from sobria.intake import classify
from sobria.optimizer import PRESETS, optimise
from sobria.router import pareto_front, recommend


@pytest.fixture(scope="session")
def eng():
    return LoadedEngine()


# ------------------------------------------------------------------ parsing
def test_to_num_parses_dataset_formats():
    s = pd.Series(["85%", "--", "1,079", "−11", None])
    out = _to_num(s)
    assert out.iloc[0] == 85 and math.isnan(out.iloc[1])
    assert out.iloc[2] == 1079 and out.iloc[3] == -11 and math.isnan(out.iloc[4])
    assert out.dtype == "float64"


@pytest.mark.parametrize("name,expected", [
    ("GPT-5 (high)", "high"), ("GPT-5 (minimal)", "minimal"), ("o3", "reasoning"),
    ("Kimi K2 Thinking", "reasoning"), ("Llama 3.3 70B", "none"), ("GPT-4.1 mini", "none"),
])
def test_reasoning_mode(name, expected):
    assert reasoning_mode(name) == expected


# ------------------------------------------------------------------ impact model
def test_impact_model_decomposition():
    im = ImpactModel(ttft=10, tps=100, w=0.2, carbon_per_wh=0.3, water_per_wh=5,
                     min_f=0.9, max_f=1.1, rel_std=0.4)
    assert im.energy(1000) == pytest.approx(0.2 * (10 + 10))
    assert im.fixed_energy() + im.per_token_energy() * 1000 == pytest.approx(im.energy(1000))


def test_hybrid_matches_observations_and_is_monotonic(eng):
    row = eng.catalog.loc["GPT-4.1"]
    for L in (300, 1000, 1500):
        obs = row[f"obs_energy_{L}"]
        if not pd.isna(obs):
            assert hybrid_energy(row, L) == pytest.approx(obs, rel=1e-9)
    vals = [hybrid_energy(row, L) for L in range(100, 3000, 100)]
    assert all(b >= a - 1e-12 for a, b in zip(vals, vals[1:]))


def test_carbon_and_water_follow_energy(eng):
    row = eng.catalog.iloc[0]
    im = impacts(row, 1000)
    assert im["carbon_g"] == pytest.approx(im["energy_wh"] * row["carbon_per_wh"])
    assert im["water_ml"] == pytest.approx(im["energy_wh"] * row["water_per_wh"])
    assert im["energy_min_wh"] <= im["energy_wh"] <= im["energy_max_wh"]


# ------------------------------------------------------------------ router
@pytest.mark.parametrize("task", list(C.TASKS))
def test_recommendation_respects_quality_and_beats_baseline(eng, task):
    r = recommend(eng.catalog, eng.scores, task, 1000, min_rel_quality=0.9)
    rec = r["recommended"]
    assert rec is not None
    assert rec["rel_quality"] >= 0.9 - 1e-9
    assert rec["energy_wh"] <= r["baseline"]["energy_wh"] + 1e-12
    feas = [c for c in r["candidates"] if c["feasible"]]
    assert rec["energy_wh"] == pytest.approx(min(c["energy_wh"] for c in feas))


def test_latency_and_host_constraints(eng):
    r = recommend(eng.catalog, eng.scores, "writing", 300, min_rel_quality=0.5,
                  max_ttft=2, hosts=["AWS"])
    assert r["recommended"]["ttft_s"] <= 2
    assert r["recommended"]["host"] == "AWS"


def test_infeasible_returns_message(eng):
    r = recommend(eng.catalog, eng.scores, "writing", 300, min_rel_quality=0.99, max_ttft=0.1)
    assert r["recommended"] is None and "message" in r


def test_named_baseline_and_objectives(eng):
    for obj, col in (("energy", "energy_wh"), ("carbon", "carbon_g"), ("water", "water_ml")):
        r = recommend(eng.catalog, eng.scores, "code", 1000, objective=obj,
                      baseline=C.DEFAULT_BASELINE_MODEL)
        assert r["baseline"]["model"] == C.DEFAULT_BASELINE_MODEL
        assert r["savings"][obj]["pct"] >= 0
        assert 0 <= r["decision_confidence"] <= 1


def test_pareto_front_is_non_dominated():
    df = pd.DataFrame({"c": [1, 2, 3, 4], "quality": [10, 30, 20, 40]}, index=list("abcd"))
    assert pareto_front(df, "c") == ["a", "b", "d"]


# ------------------------------------------------------------------ optimiser
@pytest.mark.parametrize("preset", list(PRESETS))
def test_presets_are_feasible_and_respect_k(eng, preset):
    r = optimise(eng.catalog, eng.scores, PRESETS[preset]["lines"], max_models=3)
    assert r["status"] == "ok"
    assert len(r["models_used"]) <= 3
    assert r["totals_month"]["optimised"]["energy"] <= r["totals_month"]["best_quality_per_task"]["energy"] + 1e-6
    for a, ln in zip(r["allocation"], PRESETS[preset]["lines"]):
        assert a["rel_quality"] >= ln["min_rel_quality"] - 1e-9


def test_optimiser_k1_matches_bruteforce(eng):
    lines = [{"task": "code", "requests": 1000, "tokens": 1000, "min_rel_quality": 0.8},
             {"task": "science", "requests": 2000, "tokens": 1000, "min_rel_quality": 0.8}]
    r = optimise(eng.catalog, eng.scores, lines, max_models=1)
    assert r["status"] == "ok"
    best = np.inf
    for m in eng.catalog.index:
        tot = 0.0
        for ln in lines:
            rr = recommend(eng.catalog, eng.scores, ln["task"], ln["tokens"], min_rel_quality=0.0)
            c = {x["model"]: x for x in rr["candidates"]}
            if m not in c or c[m]["rel_quality"] < 0.8 - 1e-9:
                tot = np.inf
                break
            tot += ln["requests"] * c[m]["energy_wh"]
        best = min(best, tot)
    assert r["totals_month"]["optimised"]["energy"] == pytest.approx(best, rel=1e-6)


# ------------------------------------------------------------------ intake
@pytest.mark.parametrize("prompt,task", [
    ("Corrige ce bug Python dans ma fonction", "code"),
    ("Rédige un e-mail court pour décaler une réunion", "writing"),
    ("Démontrer que la suite converge et calculer sa limite", "math"),
    ("Résume ce contrat de 40 pages", "longdoc"),
])
def test_classify(prompt, task):
    assert classify(prompt)["task"] == task


# ------------------------------------------------------------------ API
@pytest.fixture(scope="session")
def client():
    from sobria.api import create_app
    return TestClient(create_app())


def test_api_endpoints(client):
    assert client.get("/api/health").json()["status"] == "ok"
    meta = client.get("/api/meta").json()
    assert set(C.TASKS) == set(meta["tasks"])
    r = client.post("/api/recommend", json={"task": "code", "tokens": 1000}).json()
    assert r["recommended"]["model"] and r["price_curve"]
    assert client.post("/api/recommend", json={"task": "nope"}).status_code == 400
    o = client.post("/api/optimise", json={"lines": PRESETS["startup"]["lines"]}).json()
    assert o["status"] == "ok"
    assert client.post("/api/optimise", json={"lines": []}).status_code == 400
    assert client.post("/api/classify", json={"prompt": "écris du code python"}).json()["task"] == "code"
    assert client.get("/api/insights").status_code == 200
    assert client.get("/api/evaluation").status_code == 200
    assert client.get("/api/trends/GPT-5 (high)").status_code == 200
    assert client.get("/api/trends/inconnu").status_code == 404
    assert client.get("/").status_code == 200
