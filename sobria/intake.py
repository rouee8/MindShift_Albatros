"""Prompt intake: guess the task type and the expected answer length.

Deliberately a transparent keyword heuristic (FR + EN), running locally at
zero energy cost: calling an LLM to decide which LLM to call would spend part
of the energy we try to save. The user always sees and can override the guess.
"""
from __future__ import annotations

import re
import unicodedata

from . import config as C

KEYWORDS = {
    "code": ["code", "python", "javascript", "java", "c++", "sql", "fonction", "function",
             "bug", "debug", "erreur", "error", "stack trace", "script", "api", "regex",
             "classe", "class ", "compile", "refactor", "algorithme", "algorithm", "git"],
    "math": ["equation", "équation", "intégrale", "integral", "dérivée", "derivative",
             "démontrer", "prove", "théorème", "theorem", "probabilité", "probability",
             "calculer", "calculate", "matrice", "matrix", "limite", "suite", "polynôme"],
    "science": ["physique", "physics", "chimie", "chemistry", "biologie", "biology",
                "molécule", "molecule", "quantique", "quantum", "génétique", "protéine",
                "réaction", "thermodynamique", "cellule", "scientifique"],
    "writing": ["email", "e-mail", "mail", "lettre", "letter", "reformule", "rephrase",
                "rédige", "write", "corrige l'orthographe", "traduis", "translate",
                "post linkedin", "message", "slogan", "ton ", "résumé de", "introduction"],
    "longdoc": ["document", "pdf", "rapport ci-joint", "contrat", "contract", "article",
                "synthèse", "synthétise", "summarize", "résume ce", "transcript",
                "compte rendu", "plusieurs pages", "long texte", "livre"],
    "agent": ["outil", "tool", "agent", "automatise", "automate", "workflow", "api call",
              "terminal", "commande", "shell", "navigue", "réserve", "planifie les étapes"],
    "factual": ["qui est", "who is", "quand", "when did", "quelle est la capitale",
                "combien", "how many", "date de", "définition", "definition", "c'est quoi",
                "what is", "fait", "vrai ou faux"],
    "business": ["business plan", "stratégie", "strategy", "marché", "market", "client",
                 "présentation", "presentation", "budget", "kpi", "analyse financière",
                 "rapport", "proposition commerciale", "slides"],
    "vision": ["image", "photo", "schéma", "diagram", "graphique ci-joint", "capture",
               "screenshot", "figure"],
}

LONG_HINTS = ["détaillé", "detailed", "complet", "exhaustif", "rapport", "dissertation",
              "plan complet", "step by step", "étape par étape", "article de", "tutoriel"]
SHORT_HINTS = ["en une phrase", "one sentence", "court", "short", "bref", "brief",
               "oui ou non", "yes or no", "en 3 mots", "titre", "slogan", "rapidement"]


def _norm(s: str) -> str:
    return unicodedata.normalize("NFC", s.lower())


def classify(prompt: str) -> dict:
    p = _norm(prompt)
    scores = {t: sum(1 for k in kws if k in p) for t, kws in KEYWORDS.items()}
    if re.search(r"```|def |\{|\};|=>|\bimport\b", prompt):
        scores["code"] += 3
    total = sum(scores.values())
    task = max(scores, key=scores.get) if total else "writing"
    conf = scores[task] / total if total else 0.0

    tokens = C.TASKS[task]["default_tokens"]
    if any(h in p for h in LONG_HINTS):
        tokens = 1500
    if any(h in p for h in SHORT_HINTS):
        tokens = 300
    ranked = sorted(((t, s) for t, s in scores.items() if s), key=lambda x: -x[1])
    return {"task": task, "task_label": C.TASKS[task]["label"], "confidence": round(conf, 2),
            "tokens": tokens, "signals": [{"task": t, "hits": s} for t, s in ranked[:4]],
            "method": "heuristique par mots-clés (locale, coût énergétique nul)"}
