# NYC 311 Analytics

Analyse des demandes citoyennes 311 de New York : quels types de plaintes augmentent, où, quand, et en combien de temps la ville les traite.

Source : [311 Service Requests from 2020 to Present](https://data.cityofnewyork.us/d/erm2-nwe9) (NYC Open Data, mise à jour quotidienne).

## Avancement

- [x] Étape 1 — Extraction mensuelle fiable depuis l'API
- [x] Étape 2 — Nettoyage et passage en Parquet
- [x] Étape 3 — Chargement PostgreSQL
- [x] Étape 4 — Analyses SQL
- [ ] Étape 5 — Tableau de bord
- [x] Étape 6 — Automatisation et intégration continue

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

## Étape 2 — Nettoyage

```
data/raw/nyc311/mois=AAAA-MM/*.json ──> lire ──> nettoyer ──> valider ──┬──> data/clean/nyc311/mois=AAAA-MM/demandes.parquet
                                                                        └──> data/rejected/nyc311/mois=AAAA-MM/rejets.parquet
```

| Règle | Traitement |
|---|---|
| Champ absent du JSON | Colonne garantie, valeur manquante |
| Doublon de `unique_key` | Rejeté (première occurrence conservée) |
| Date de création illisible, type ou identifiant manquant | Rejeté avec sa raison |
| Clôture antérieure à la création | Conservé, signalé (`anomalie_cloture`), exclu du calcul de délai |
| Code postal ZIP+4 ou invalide | Ramené à 5 chiffres, sinon vide |
| Coordonnées hors de New York | Effacées |
| Arrondissement `Unspecified` | Vide |
| Centaines de types de plaintes | Regroupés en catégories : Bruit, Logement, Propreté, Voirie et stationnement, Autre |

Colonnes ajoutées : `delai_resolution_h`, `categorie`, `jour`, `heure`, `jour_semaine`.

## Étape 3 — Chargement PostgreSQL

```
clean/mois=AAAA-MM/demandes.parquet ──> préparer ──> BEGIN
                                                     DELETE du mois
                                                     COPY (insertion en masse)
                                                     contrôle : lignes en base = lignes envoyées
                                                     journal nyc311.chargements
                                                     COMMIT  (ou ROLLBACK si une étape échoue)
```

- Schéma `sql/schema.sql` : types exacts, clé primaire, contraintes `CHECK`, index sur les colonnes d'analyse.
- Un mois rechargé remplace l'ancien (idempotent) ; un chargement qui échoue ne modifie rien (transaction).
- 300 000 lignes chargées en 6 à 7 secondes avec `COPY`.

## Étape 4 — Analyses SQL

Vues d'analyse (`sql/vues.sql`), lues directement par le tableau de bord :

| Vue | Question métier | Technique SQL |
|---|---|---|
| `v_volume_mensuel` | Quelles catégories augmentent ? | `LAG`, part du mois avec `SUM() OVER` |
| `v_top_plaintes_arrondissement` | Que signale-t-on le plus dans chaque arrondissement ? | `ROW_NUMBER` + départage |
| `v_delais_resolution` | Combien de temps pour traiter une plainte ? | Médiane et 90e centile (`PERCENTILE_CONT`) |
| `v_bruit_heure_jour` | Quand le bruit est-il signalé ? | Agrégat jour × heure (carte de chaleur) |
| `v_volume_quotidien` | Quelle tendance de fond ? | Moyenne mobile 7 jours (`ROWS BETWEEN`) |
| `v_retards_30j` | Quelle part reste sans réponse après 30 jours ? | `COUNT(*) FILTER` |
| `v_qualite_mensuelle` | Que les analyses ne voient-elles pas ? | Taux de valeurs manquantes |

## Étape 6 — Automatisation

```bash
python -m src.pipeline                                   # retraite les 2 derniers mois terminés
python -m src.pipeline --depuis 2026-01 --jusqua 2026-10 # rattrapage historique
make test | make pipeline | make rattrapage DEPUIS=... JUSQUA=...
```

- **Fenêtre glissante** : les 2 derniers mois terminés sont retraités à chaque exécution, car des demandes récentes sont clôturées après coup. L'idempotence de chaque étape rend ce retraitement sans risque.
- **Isolation des échecs** : un mois en erreur n'empêche pas les autres ; le pipeline se termine avec le code 1 et la liste des mois à relancer.
- **Intégration continue** : `.github/workflows/tests.yml` lance les tests sur un PostgreSQL éphémère à chaque push.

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
python -m src.transform --annee 2026 --mois 10 # nettoyage du mois
python -m src.load --annee 2026 --mois 10      # chargement PostgreSQL
python -m src.analyses                         # vues d'analyse + résumé
pytest                                         # tests
```

## Stack

Python · requests · Pandas · Parquet · PostgreSQL · pytest
