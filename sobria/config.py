"""Central configuration: paths, column names, task profiles.

Everything that encodes a *modelling choice* lives here so it can be reviewed
(and defended) in one place.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_CSV = ROOT / "master_environmental_dataset.csv"
PROCESSED_DIR = ROOT / "data" / "processed"
REPORTS_DIR = ROOT / "reports"

# --------------------------------------------------------------------------
# Raw column names (exactly as in master_environmental_dataset.csv)
# --------------------------------------------------------------------------
C_DATE = "SnapshotDate"
C_MODEL = "Model"
C_API = "API ID"
C_COMPANY = "Company"
C_SIZE = "Size"
C_HW = "Hardware"
C_HOST = "Host"
C_LENGTH = "length"
C_TOKENS = "Query Length"
C_CTX = "ContextWindow"
C_TTFT = "First AnswerToken (s)"
C_TPS = "MedianTokens/s"
C_AAII = "Artificial Analysis Intelligence Index"

INFRA_COLS = [
    "GPUs Power Draw", "Non-GPUs Power Draw", "Max GPU Power Utilization",
    "Min GPU Power Utilization", "Non-GPU Power Utilization", "PUE",
    "WUE (Site)", "WUE (Source)", "CIF",
]

# Impact columns we rely on (per query). The 30 "impact" columns follow the
# pattern [Mean|Std] [Min|Max|Combined] [quantity].
IMPACT = {
    "energy": ("Energy (Wh)", "Wh"),
    "carbon": ("Carbon (gCO2e)", "gCO2e"),
    "water": ("Water (Site & Source, mL)", "mL"),
}


def impact_col(stat: str, scenario: str, quantity: str) -> str:
    """impact_col('Mean', 'Combined', 'energy') -> 'Mean Combined Energy (Wh)'."""
    return f"{stat} {scenario} {IMPACT[quantity][0]}"


# Benchmarks stored as "85%" strings in the raw file -> parsed to floats 0-100.
BENCHMARKS = {
    "livecodebench": "LiveCodeBench (Coding)",
    "scicode": "SciCode (Coding)",
    "terminalbench": "Terminal-Bench Hard (Agentic Coding & Terminal Use)",
    "aime25": "AIME 2025 (Competition Math)",
    "gpqa": "GPQA Diamond (Scientific Reasoning)",
    "hle": "Humanity's Last Exam (Reasoning & Knowledge)",
    "ifbench": "IFBench (Instruction Following)",
    "lcr": "AA-LCR (Long Context Reasoning)",
    "tau2": "\U0001d70f²-Bench Telecom (Agentic Tool Use)",
    "omni_acc": "AA-OmniscienceAccuracy",
    "omni_nonhallu": "AA-OmniscienceNon-HallucinationRate",
    "gdpval": "GDPval-AA",
    "mmmu": "MMMU-Pro (Visual Reasoning)",
}
BENCH_LABELS = {
    "livecodebench": "LiveCodeBench", "scicode": "SciCode",
    "terminalbench": "Terminal-Bench Hard", "aime25": "AIME 2025",
    "gpqa": "GPQA Diamond", "hle": "Humanity's Last Exam", "ifbench": "IFBench",
    "lcr": "AA-LCR", "tau2": "τ²-Bench Telecom",
    "omni_acc": "Omniscience Accuracy", "omni_nonhallu": "Non-Hallucination",
    "gdpval": "GDPval-AA", "mmmu": "MMMU-Pro",
}

# --------------------------------------------------------------------------
# Task profiles: which benchmarks measure the quality a user needs for a task.
# Weights are explicit modelling choices (documented in docs/04_methodes.md).
# --------------------------------------------------------------------------
TASKS = {
    "code": {
        "label": "Programmation", "icon": "code",
        "desc": "Écrire, corriger ou expliquer du code",
        "weights": {"livecodebench": 0.4, "scicode": 0.3, "terminalbench": 0.3},
        "default_tokens": 1000,
    },
    "math": {
        "label": "Mathématiques", "icon": "sigma",
        "desc": "Problèmes et démonstrations mathématiques",
        "weights": {"aime25": 1.0},
        "default_tokens": 1000,
    },
    "science": {
        "label": "Raisonnement scientifique", "icon": "flask",
        "desc": "Questions expertes : physique, chimie, biologie",
        "weights": {"gpqa": 0.6, "hle": 0.4},
        "default_tokens": 1000,
    },
    "writing": {
        "label": "Rédaction & consignes", "icon": "pen",
        "desc": "E-mails, reformulation, respect de consignes précises",
        "weights": {"ifbench": 1.0},
        "default_tokens": 300,
    },
    "longdoc": {
        "label": "Analyse de longs documents", "icon": "doc",
        "desc": "Synthèse, RAG, questions sur des documents longs",
        "weights": {"lcr": 1.0},
        "default_tokens": 1000,
    },
    "agent": {
        "label": "Agents & outils", "icon": "bolt",
        "desc": "Appels d'outils, workflows agentiques, terminal",
        "weights": {"tau2": 0.5, "terminalbench": 0.5},
        "default_tokens": 1000,
    },
    "factual": {
        "label": "Questions factuelles", "icon": "check",
        "desc": "Exactitude des faits, faible hallucination",
        "weights": {"omni_acc": 0.5, "omni_nonhallu": 0.5},
        "default_tokens": 300,
    },
    "business": {
        "label": "Tâches professionnelles", "icon": "brief",
        "desc": "Livrables métier (analyses, rapports, présentations)",
        "weights": {"gdpval": 1.0},
        "default_tokens": 1500,
    },
    "vision": {
        "label": "Compréhension d'images", "icon": "eye",
        "desc": "Raisonnement sur images et schémas",
        "weights": {"mmmu": 1.0},
        "default_tokens": 300,
    },
}

# Catalogue window: impacts are aggregated over the most recent days so that
# daily noise (latency / throughput fluctuations) is smoothed and all output
# lengths are available (the last snapshot alone lacks some lengths).
CATALOG_WINDOW_DAYS = 49

# A model needs at least this many *observed* benchmarks to enter
# quality-constrained routing (otherwise its quality would be mostly imputed).
MIN_OBSERVED_BENCHMARKS = 5

# Reference ("baseline") policy used when the user does not choose one.
DEFAULT_BASELINE_MODEL = "GPT-5 (high)"

# Equivalence factors are *derived from the dataset itself* (ratio of the
# provided "1B prompts" equivalence columns to the provided totals) so that no
# external data is introduced. Computed in sobria.data.equivalence_factors().
