# 06 — Diagrammes techniques de SobrIA

Chaque diagramme est fourni **deux fois** :

- en **image PNG** (dossier `diagrammes/`), lisible partout ;
- en **code Mermaid**, qui s'affiche automatiquement sur GitHub, dans VS Code (extension Markdown Preview Mermaid) ou sur <https://mermaid.live>, et qui reste modifiable.

Tous les diagrammes ont été construits à partir du **code réel** : les instructions `import` des modules, les routes de `sobria/api.py`, les fonctions appelées par `web/app.js`. Rien n'y est ajouté qui n'existe pas dans le projet.

---

## 1. Diagramme d'architecture logicielle

![Architecture logicielle](diagrammes/01_architecture.png)

```mermaid
flowchart TB
  subgraph CLIENT["Client : navigateur (web/)"]
    HTML[index.html] --- JS["app.js (vanilla JS)"] --- CSS[styles.css] --- EC["ECharts 5.6.0 (vendor)"]
  end
  subgraph API["Couche API : sobria/api.py (FastAPI + Pydantic, Uvicorn via run.py)"]
    R1["POST /api/classify"]; R2["POST /api/recommend"]; R3["POST /api/optimise"]
    R4["GET /api/meta, /api/catalog"]; R5["GET /api/insights, /api/trends/{model}"]; R6["GET /api/evaluation"]
  end
  subgraph ENGINE["Moteur : package sobria/ (en mémoire)"]
    ENG["engine.py : LoadedEngine"]; INT["intake.py"]; ROU["router.py"]; OPT["optimizer.py"]; CAT["catalog.py"]
  end
  subgraph FILES["Artefacts"]
    PROC["data/processed/*.csv, *.json"]; REP["reports/*.json"]
  end
  subgraph OFF["Pipeline hors-ligne : pipeline/build.py"]
    DATA["data.py"]; QUAL["quality.py"]; INS["insights.py"]; EVA["evaluation.py"]
  end
  CSV[("master_environmental_dataset.csv")]
  JS <-->|"HTTP + JSON (fetch)"| API
  API --> ENGINE
  OPT --> ROU --> CAT
  PROC -->|lecture au démarrage| ENG
  CSV --> OFF -->|écrit| FILES
```

**Explication simple.** De haut en bas : le **navigateur** affiche l'interface et envoie des requêtes HTTP ; la **couche API** reçoit ces requêtes, vérifie les paramètres et appelle le **moteur** ; le moteur calcule à partir des **artefacts** chargés en mémoire au démarrage ; ces artefacts ont été produits une fois par le **pipeline hors-ligne** à partir du CSV officiel. C'est une architecture **client-serveur** dont le serveur est un **monolithe modulaire en couches**.

---

## 2. Diagramme de composants

![Diagramme de composants](diagrammes/02_composants.png)

```mermaid
flowchart TB
  run[run.py] --> api[api.py]
  run --> build[pipeline/build.py]
  api --> engine[engine.py]
  api --> intake[intake.py]
  api --> optimizer[optimizer.py]
  api --> router[router.py]
  api --> catalog[catalog.py]
  build --> data[data.py]
  build --> engine
  build --> insights[insights.py]
  build --> evaluation[evaluation.py]
  engine --> quality[quality.py]
  engine --> catalog
  engine --> data
  optimizer --> router
  optimizer --> catalog
  router --> catalog
  insights --> catalog
  evaluation --> quality
  evaluation --> catalog
  evaluation --> insights
  evaluation --> router
```

**Explication simple.** Une flèche A → B signifie « le fichier A importe le fichier B » (relevé avec les lignes `import` du code). `config.py` est importé par tous les modules ; il n'est pas dessiné pour garder le schéma lisible. On voit que **`catalog.py` est la brique de base** (le calcul d'impact) : presque tout en dépend. Les modules verts servent chaque requête ; les violets ne servent qu'au pipeline hors-ligne. `run.py` importe `pipeline.build` seulement si les artefacts manquent (import différé dans `main()`), et `optimizer.py` importe `catalog.impacts` à l'intérieur de la fonction, seulement quand la référence n'est pas éligible.

---

## 3. Diagramme de flux de données (DFD niveau 1)

![Flux de données](diagrammes/03_flux_donnees.png)

```mermaid
flowchart LR
  CSV[("CSV officiel<br/>59 926 × 109")] -->|lignes brutes| P1["1. Nettoyer<br/>data.clean()"]
  P1 --> P2["2. Estimer l'impact<br/>catalog.build_catalog()"] --> D1[("catalog.csv")]
  P1 --> P3["3. Scorer la qualité<br/>quality.*"] --> D2[("task_scores.csv")]
  P1 -->|données propres| P4["4. Évaluer<br/>evaluation.py, insights.py"] --> D3[("reports/ + insights")]
  D1 --> P5["5. Décider<br/>router.recommend(), optimizer.optimise()"]
  D2 --> P5
  U(["Utilisateur"]) -->|paramètres| P5
  P5 -->|recommandation / allocation| P6["6. Afficher<br/>api.py → app.js → ECharts"]
  D3 -->|constats, preuves| P6
  P6 -->|résultats| U
```

**Explication simple.** Le DFD suit **les données**, pas le code. Le CSV est nettoyé (1), puis sert à estimer l'impact de chaque modèle (2), à noter la qualité par tâche (3) et à produire les preuves (4). Ces résultats sont stockés dans des fichiers (cylindres). Quand l'utilisateur donne ses paramètres, l'étape de décision (5) combine catalogue et scores ; l'affichage (6) présente la décision et les preuves.

---

## 4. Diagramme de séquence du Copilote

![Séquence du Copilote](diagrammes/04_sequence_copilote.png)

```mermaid
sequenceDiagram
  actor U as Utilisatrice
  participant UI as app.js
  participant API as api.py
  participant IN as intake.py
  participant RO as router.py
  participant CA as catalog.py
  U->>UI: saisit la requête, clique « Analyser la requête »
  UI->>API: POST /api/classify {prompt}
  API->>IN: classify(prompt)
  IN-->>API: {task, tokens, confidence}
  API-->>UI: JSON
  UI->>UI: setTask() + curseur tokens → runRec() (debounce 200 ms)
  UI->>API: POST /api/recommend {task, tokens, min_rel_quality, objective, baseline, …}
  API->>RO: recommend(catalog, scores, …)
  RO->>CA: candidates() → impacts(row, tokens) pour chaque modèle éligible
  CA-->>RO: énergie (hybride), carbone, eau, Min/Max, écart-type
  RO->>RO: référence · filtres (qualité, latence, hébergeurs) · pareto_front()
  RO->>RO: tri par coût → recommandé · économies · confiance Φ(z)
  API->>RO: quality_price_curve() : recommend() pour 13 seuils (70 % → 100 %)
  API-->>UI: JSON (recommandation, candidats, Pareto, courbe)
  UI-->>U: carte, indicateurs, nuage de Pareto, courbe, alternatives
```

**Explication simple.** Deux allers-retours : d'abord la **classification** de la requête (quelle tâche, quelle longueur), puis la **recommandation**. Toute modification d'un curseur relance seulement le second aller-retour (après 200 ms sans nouveau mouvement, grâce au *debounce*). Le serveur calcule la recommandation et la courbe « prix de la qualité » ; le navigateur se contente d'afficher.

---

## 5. Diagramme de séquence de l'optimisation de flotte

![Séquence de la Flotte](diagrammes/05_sequence_flotte.png)

```mermaid
sequenceDiagram
  actor U as Utilisatrice
  participant UI as app.js
  participant API as api.py
  participant OP as optimizer.py
  participant RO as router.py
  participant HI as scipy.milp (HiGHS)
  U->>UI: choisit un profil ou édite les usages, K, référence, croissance
  UI->>API: POST /api/optimise {lines[], max_models, objective, baseline, growth_monthly}
  API->>API: validation Pydantic + tâches/référence connues (sinon HTTP 400)
  API->>OP: optimise(catalog, scores, lines, …)
  OP->>RO: candidates(task, tokens) pour chaque usage
  RO-->>OP: modèles × impacts × qualité relative
  OP->>OP: coûts N·c, bornes (0 si non conforme), contraintes A, B, K
  OP->>HI: milp(c, contraintes, integrality=1, time_limit=10 s)
  HI-->>OP: x (affectation), y (modèles retenus)
  OP->>OP: totaux vs référence et vs meilleur/tâche, projection 12 mois, équivalences
  OP-->>API: résultat (ou status « infeasible » + message)
  API-->>UI: JSON
  UI-->>U: indicateurs, allocation, projection, tableau par usage
```

**Explication simple.** L'API vérifie d'abord la demande. L'optimiseur réutilise le routeur pour connaître, pour chaque usage, l'impact et la qualité de chaque modèle. Il construit un problème mathématique (MILP) et le confie au solveur HiGHS, qui renvoie la meilleure affectation possible respectant la limite de K modèles. L'optimiseur calcule ensuite les économies, la projection sur 12 mois et les équivalences.

---

## 6. Diagramme du pipeline de traitement des données

![Pipeline de traitement](diagrammes/06_pipeline_donnees.png)

```mermaid
flowchart LR
  A["Dataset<br/>59 926 × 109<br/>402 dates, 82 modèles"] --> B["Prétraitement<br/>data.clean()<br/>→ 59 402 lignes"]
  B --> C["Analyse<br/>data.quality_report()<br/>loi physique R² 0,94"]
  C --> D["Algorithmes<br/>impact hybride · KNN · scores<br/>routage · MILP · backtest"]
  D --> E["Résultats<br/>data/processed/ · reports/"]
  E --> F["Interface<br/>FastAPI → app.js + ECharts"]
```

**Explication simple.** Les cinq premières étapes sont exécutées **une fois** par `pipeline/build.py` (≈ 2 minutes), dans cet ordre : `[1/6] Lecture + rapport qualité`, `[2/6] Nettoyage`, `[3/6] Catalogue, benchmarks, imputation`, `[4/6] Insights + tendances`, `[5/6] Courbes prix de la qualité`, `[6/6] Évaluations hors-période`. La dernière étape (interface) a lieu à chaque action de l'utilisateur.

---

## Régénérer les images

Les PNG ont été dessinés avec matplotlib par un script de documentation qui n'appartient pas au projet (l'application n'utilise pas matplotlib). Pour modifier un diagramme, le plus simple est de modifier son bloc Mermaid ci-dessus et de l'exporter depuis <https://mermaid.live>.
