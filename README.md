# SobrIA — la bonne IA, au juste coût environnemental

> Un moteur de décision qui, pour chaque requête (ou chaque usage d'une organisation), choisit le
> modèle de langage **le plus sobre en énergie, carbone ou eau** qui garde **le niveau de qualité
> dont la tâche a besoin**, puis chiffre le gain par rapport à une **référence explicite**.
> Ce gain est **prouvé par un backtest hors-période** sur le jeu de données officiel.

| Résultat (données réelles, `reports/`) | Valeur |
|---|---|
| Énergie économisée, backtest hors-période, seuil qualité 90 % | **−86 %** vs « GPT-5 (high) pour tout » · **−77 %** vs « meilleur modèle de chaque tâche » |
| Qualité conservée (moyenne pondérée) | **93 %** du meilleur modèle de chaque tâche |
| Écart à l'oracle (meilleur choix possible connaissant le futur) | **1,6 %** |
| Erreur de l'estimateur d'énergie par requête (hors-période) | **3,4 %** médiane · 13,1 % MAPE |
| Imputation des benchmarks manquants (validation croisée) | MAE **6,0 pts** (KNN) contre 15,4 pts pour la moyenne |
| Tests automatisés | 32 tests (`python -m pytest`) |

---

## 1. Démarrage rapide

Prérequis : **Python ≥ 3.10**.

> **Jeu de données.** `master_environmental_dataset.csv` (fourni par les organisateurs de MindShift 3.0,
> ≈ 72 Mo) n'est **pas inclus** dans ce dépôt. Il n'est pas nécessaire pour lancer l'application ni les
> tests : les artefacts calculés à partir de lui sont fournis dans `data/processed/` et `reports/`.
> Pour tout recalculer (`--rebuild` ou `pipeline/build.py`), placez le fichier à la racine du projet.

```bash
pip install -r requirements.txt
python run.py
```

L'application s'ouvre sur **http://127.0.0.1:8000**. Au premier lancement, si les artefacts
n'existent pas, `run.py` exécute le pipeline complet (environ 2 minutes). Les artefacts fournis
dans `data/processed/` et `reports/` rendent ce lancement immédiat.

| Commande | Rôle |
|---|---|
| `python run.py` | Lance l'app (construit les artefacts si besoin) |
| `python run.py --rebuild` | Recalcule tout depuis le CSV brut |
| `python run.py --port 8080 --no-browser` | Port personnalisé, sans ouvrir le navigateur |
| `python pipeline/build.py [--fast]` | Pipeline seul (`--fast` saute les évaluations hors-période) |
| `python -m pytest -q` | Tests (moteur, optimiseur, API) |

Aucune clé d'API, aucune connexion Internet ni aucune donnée externe ne sont nécessaires.
ECharts est embarqué dans `web/vendor/`.

## 2. Ce que fait l'application

| Vue | Pour qui | Ce qu'elle fait |
|---|---|---|
| **Copilote** | développeurs, étudiants | Décrivez une requête (détection locale de la tâche et de la longueur) puis réglez le seuil de qualité, la latence, l'objectif (énergie, carbone ou eau) et la référence. Vous obtenez le modèle recommandé, l'économie (avec la fourchette des scénarios Min/Max), la **confiance de la décision**, la frontière de Pareto, la courbe du « prix de la qualité » et les alternatives. |
| **Flotte** | entreprises, décideurs | Saisissez la charge mensuelle par usage. Un **MILP exact** affecte chaque usage au modèle le plus sobre, avec un nombre limité de modèles à intégrer. L'écran montre les économies mensuelles et sur 12 mois (avec croissance), les équivalences et la qualité conservée. |
| **Observatoire** | tous | Constats tirés des données : écart ×196 entre modèles, « taxe du raisonnement », même modèle ×3 à ×6 selon la configuration, intensité carbone et eau par hébergeur, trajectoires. |
| **Méthode & preuves** | jury | Pipeline, backtest, validation des estimateurs et de l'imputation, problèmes de qualité des données détectés. |

## 3. Structure du dépôt

```
├── master_environmental_dataset.csv   # données officielles, non modifiées (non incluses dans le dépôt, voir § 1)
├── Cahier_des_charges_…pdf            # cahier des charges (non modifié)
├── run.py                              # lanceur une commande
├── requirements.txt · LICENSE · DATA_USAGE.md
├── sobria/                             # moteur (package Python)
│   ├── config.py      # colonnes, profils de tâches, hypothèses (un seul endroit)
│   ├── data.py        # nettoyage + rapport qualité des données
│   ├── catalog.py     # modèle d'impact physique + estimateur hybride
│   ├── quality.py     # scores par tâche + imputation validée
│   ├── router.py      # routage par requête, Pareto, confiance de décision
│   ├── optimizer.py   # MILP de flotte (scipy / HiGHS)
│   ├── insights.py    # constats et tendances
│   ├── evaluation.py  # backtest hors-période, validations
│   ├── intake.py      # détection locale de la tâche
│   ├── engine.py · api.py (FastAPI)
├── pipeline/build.py                   # CSV brut → artefacts + rapports
├── web/                                # interface (HTML/CSS/JS + ECharts embarqué)
├── data/processed/                     # artefacts générés (catalogue, scores…)
├── reports/                            # métriques d'évaluation générées (JSON)
├── analysis/                           # scripts d'exploration (EDA) utilisés en phase d'analyse
├── tests/                              # pytest (32 tests)
├── Documentation_Technique/            # documentation technique complète (voir ci-dessous)
│   ├── 01_…docx à 07_…docx · 06_Diagrammes_Architecture.md
│   └── diagrammes/                     # 6 diagrammes PNG (architecture, composants, flux, séquences, pipeline)
├── docs/pitch/                         # support de présentation (PDF), courte vidéo, captures d'écran
└── Demo/VideoDEMO.mp4                  # vidéo de démonstration (5 min 28, 1920×1080)
```

## 4. Documentation

### 4.1 Documentation technique — `Documentation_Technique/`

Rédigée à partir du code source réel : chaque explication cite le fichier et la fonction qui la prouvent.

| Document | Contenu |
|---|---|
| [01_Conception_Generale.docx](Documentation_Technique/01_Conception_Generale.docx) | Idée, problème, transformation en logiciel, fonctionnalités, parcours complet d'une requête |
| [02_Architecture_Logicielle.docx](Documentation_Technique/02_Architecture_Logicielle.docx) | Client-serveur, monolithe modulaire en couches, pipeline hors-ligne ; avantages, limites, alternatives |
| [03_Langages_Frameworks_Technologies.docx](Documentation_Technique/03_Langages_Frameworks_Technologies.docx) | Langages, bibliothèques et versions, justification des choix et alternatives |
| [04_Explication_Technique_Modules.docx](Documentation_Technique/04_Explication_Technique_Modules.docx) | Copilote, Flotte (MILP), Observatoire, backtest : algorithmes, formules, exemples chiffrés |
| [05_Dataset_et_Algorithmes.docx](Documentation_Technique/05_Dataset_et_Algorithmes.docx) | Structure du dataset, nettoyage, valeurs manquantes, anomalies, imputation |
| [06_Diagrammes_Architecture.md](Documentation_Technique/06_Diagrammes_Architecture.md) | 6 diagrammes (image + Mermaid) avec explications |
| [07_Guide_Complet_Pour_Comprendre_SobrIA.docx](Documentation_Technique/07_Guide_Complet_Pour_Comprendre_SobrIA.docx) | Guide progressif, analogies, glossaire, auto-test |

### 4.2 Présentation et démonstration

| Fichier | Contenu |
|---|---|
| [docs/pitch/Presentation.pdf](docs/pitch/Presentation.pdf) | Support de présentation (7 pages) |
| [Demo/VideoDEMO.mp4](Demo/VideoDEMO.mp4) | Vidéo de démonstration de l'application (5 min 28) |
| [docs/pitch/SobrIA_demoVD.mp4](docs/pitch/SobrIA_demoVD.mp4) | Courte vidéo (25 s) |
| `docs/pitch/img/` | Captures d'écran des 4 onglets |
| [DATA_USAGE.md](DATA_USAGE.md) | Déclaration d'usage des données |

## 5. Conformité au cahier des charges

| Exigence | Où |
|---|---|
| Problème concret lié à la consommation de ressources de l'IA | Choix du modèle par défaut surdimensionné (`Documentation_Technique/01_Conception_Generale.docx`) |
| S'appuyer sur les données fournies | 100 % des chiffres viennent du CSV ; aucune donnée externe |
| Amélioration vs une **référence clairement définie** | Deux références : « GPT-5 (high) pour tout » et « meilleur modèle de chaque tâche » ; backtest hors-période |
| Cible justifiée + métrique de succès | Cible = *décision* (quel modèle, pour quelle tâche, sous quelles contraintes) ; métrique = % d'énergie évitée à qualité ≥ seuil |
| Prototype fonctionnel | `python run.py` |
| README, dépendances, licence | ce fichier, `requirements.txt`, `LICENSE` |
| Présentation | `docs/pitch/Presentation.pdf` |
| Documentation technique | `Documentation_Technique/` |
| Déclaration d'usage | `DATA_USAGE.md` |
| Démonstration enregistrée (présélection n° 5) | `Demo/VideoDEMO.mp4` |
| Dépôt GitHub accessible (présélection n° 1) | https://github.com/rouee8/MindShift_Albatros |
