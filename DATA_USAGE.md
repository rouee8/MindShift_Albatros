# Déclaration d'usage des données

## Données utilisées

| Source | Usage |
|---|---|
| `master_environmental_dataset.csv`, fourni par les organisateurs de MindShift 3.0 | **Seule** source de données du projet : catalogue des modèles, impacts par requête, benchmarks de qualité, performance, paramètres d'infrastructure, facteurs d'équivalence |

## Données externes

**Aucune.**

- Les facteurs d'équivalence (voiture thermique, piscine olympique, eau potable annuelle) sont
  **dérivés du dataset lui-même** : le rapport entre les colonnes d'équivalence et les totaux
  fournis est constant sur toutes les lignes. Valeurs obtenues : 4,6 tCO₂e par voiture et par an,
  2 500 kL par piscine, 1,2 kL par personne et par an.
- L'équivalence « vol transatlantique » n'est pas utilisée, car son facteur implicite varie
  d'une ligne à l'autre (de 60 à 504 tCO₂e).

## Logiciels tiers

| Composant | Licence |
|---|---|
| Apache ECharts 5.6.0 (`web/vendor/echarts.min.js`) | Apache 2.0 |
| pandas, NumPy, SciPy (HiGHS), scikit-learn, FastAPI, Uvicorn, Pydantic | BSD / MIT |

## Modèles d'IA

Aucun modèle d'IA n'est appelé à l'exécution : la détection de la tâche est une heuristique
locale. Aucun modèle n'a été entraîné sur des données externes.
