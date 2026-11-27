-- =========================================================================
-- Couche d'analyse NYC 311 : des vues que Power BI et les analystes lisent.
-- CREATE OR REPLACE : relançable sans risque.
-- =========================================================================

-- 1. Volume mensuel par catégorie et évolution par rapport au mois précédent
--    LAG prend la ligne précédente, pas forcément le mois précédent : si un mois
--    manque, on ne calcule pas d'évolution plutôt que d'en afficher une fausse.
CREATE OR REPLACE VIEW nyc311.v_volume_mensuel AS
WITH mensuel AS (
    SELECT mois, categorie, COUNT(*) AS demandes
    FROM nyc311.demandes
    GROUP BY mois, categorie
),
avec_precedent AS (
    SELECT *,
           CASE WHEN LAG(mois) OVER w = mois - INTERVAL '1 month'
                THEN LAG(demandes) OVER w END AS demandes_mois_precedent
    FROM mensuel
    WINDOW w AS (PARTITION BY categorie ORDER BY mois)
)
SELECT
    mois,
    categorie,
    demandes,
    demandes_mois_precedent,
    ROUND(100.0 * (demandes - demandes_mois_precedent) / NULLIF(demandes_mois_precedent, 0), 1)
        AS evolution_pct,
    ROUND(100.0 * demandes / SUM(demandes) OVER (PARTITION BY mois), 1) AS part_du_mois_pct
FROM avec_precedent;


-- 2. Top 5 des types de plainte dans chaque arrondissement
CREATE OR REPLACE VIEW nyc311.v_top_plaintes_arrondissement AS
WITH comptes AS (
    SELECT borough, complaint_type, COUNT(*) AS demandes
    FROM nyc311.demandes
    WHERE borough IS NOT NULL
    GROUP BY borough, complaint_type
),
classes AS (
    SELECT *,
           ROW_NUMBER() OVER (PARTITION BY borough
                              ORDER BY demandes DESC, complaint_type) AS rang
    FROM comptes
)
SELECT borough, rang, complaint_type, demandes
FROM classes
WHERE rang <= 5;


-- 3. Délais de résolution : médiane et 90e centile plutôt que la moyenne
CREATE OR REPLACE VIEW nyc311.v_delais_resolution AS
SELECT
    categorie,
    COUNT(*)                                                         AS demandes_cloturees,
    ROUND(AVG(delai_resolution_h), 1)                                AS delai_moyen_h,
    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY delai_resolution_h)::numeric, 1) AS delai_median_h,
    ROUND(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY delai_resolution_h)::numeric, 1) AS delai_p90_h
FROM nyc311.demandes
WHERE delai_resolution_h IS NOT NULL
GROUP BY categorie;


-- 4. Carte de chaleur du bruit : jour de la semaine x heure
CREATE OR REPLACE VIEW nyc311.v_bruit_heure_jour AS
SELECT
    jour_semaine,
    CASE jour_semaine WHEN 0 THEN 'lundi' WHEN 1 THEN 'mardi' WHEN 2 THEN 'mercredi'
                      WHEN 3 THEN 'jeudi' WHEN 4 THEN 'vendredi' WHEN 5 THEN 'samedi'
                      ELSE 'dimanche' END AS jour_nom,
    heure,
    COUNT(*) AS demandes
FROM nyc311.demandes
WHERE categorie = 'Bruit'
GROUP BY jour_semaine, heure;


-- 5. Volume quotidien et moyenne mobile sur 7 jours (lisse les effets de semaine)
CREATE OR REPLACE VIEW nyc311.v_volume_quotidien AS
WITH jours AS (
    SELECT jour, COUNT(*) AS demandes
    FROM nyc311.demandes
    GROUP BY jour
)
SELECT
    jour,
    demandes,
    ROUND(AVG(demandes) OVER (ORDER BY jour ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 0)
        AS moyenne_mobile_7j
FROM jours;


-- 6. Demandes toujours ouvertes plus de 30 jours après leur création (retard)
CREATE OR REPLACE VIEW nyc311.v_retards_30j AS
SELECT
    categorie,
    COUNT(*)                                                    AS demandes_de_plus_de_30j,
    COUNT(*) FILTER (WHERE closed_date IS NULL)                 AS encore_ouvertes,
    ROUND(100.0 * COUNT(*) FILTER (WHERE closed_date IS NULL) / COUNT(*), 1) AS taux_ouvertes_pct
FROM nyc311.demandes
WHERE created_date < (SELECT MAX(charge_le) FROM nyc311.demandes)::timestamp - INTERVAL '30 days'
GROUP BY categorie;


-- 7. Couverture des données : ce que les analyses ne voient pas
CREATE OR REPLACE VIEW nyc311.v_qualite_mensuelle AS
SELECT
    mois,
    COUNT(*) AS demandes,
    ROUND(100.0 * COUNT(*) FILTER (WHERE borough IS NULL) / COUNT(*), 1)       AS sans_arrondissement_pct,
    ROUND(100.0 * COUNT(*) FILTER (WHERE latitude IS NULL) / COUNT(*), 1)      AS sans_coordonnees_pct,
    ROUND(100.0 * COUNT(*) FILTER (WHERE closed_date IS NULL) / COUNT(*), 1)   AS non_cloturees_pct,
    COUNT(*) FILTER (WHERE anomalie_cloture)                                   AS anomalies_cloture
FROM nyc311.demandes
GROUP BY mois;
