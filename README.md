# NYC 311 Analytics

Analyse des demandes citoyennes 311 de New York : quels types de plaintes augmentent, où, quand, et en combien de temps la ville les traite.

Source : [311 Service Requests from 2020 to Present](https://data.cityofnewyork.us/d/erm2-nwe9) (NYC Open Data, mise à jour quotidienne).

## Avancement

- [x] Étape 1 — Extraction mensuelle fiable depuis l'API
- [ ] Étape 2 — Nettoyage et passage en Parquet
- [ ] Étape 3 — Chargement PostgreSQL
- [ ] Étape 4 — Analyses SQL
- [ ] Étape 5 — Tableau de bord

## Étape 1 — Extraction

```
API Socrata ──> compter ──> pages de 50 000 (tri par unique_key) ──> data/raw/nyc311/mois=AAAA-MM/
                   │                                                          │
                   └───────────── contrôle : reçues = annoncées ◄─────────────┘
```

| Garantie | Comment |
|---|---|
| Complétude | `count(*)` avant, comparaison après ; le script échoue si les chiffres diffèrent |
| Pas de trou ni doublon | Pagination triée sur `unique_key` |
| Résistance réseau | 5 tentatives avec attente exponentielle sur 429 et 5xx |
| Idempotence | Écriture dans un dossier temporaire puis remplacement du mois |
| Traçabilité | `_manifeste.json` : période, date d'extraction, lignes annoncées et reçues |

## Installation

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # ajouter le jeton NYC Open Data
```

## Utilisation

```bash
python -m src.extract --annee 2026 --mois 10   # un mois précis
python -m src.extract                          # par défaut : le mois précédent
pytest                                         # tests
```

## Stack

Python · requests · Pandas · Parquet · PostgreSQL · pytest
