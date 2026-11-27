-- Schéma du projet NYC 311 : relançable sans risque (IF NOT EXISTS)
CREATE SCHEMA IF NOT EXISTS nyc311;

CREATE TABLE IF NOT EXISTS nyc311.demandes (
    unique_key          BIGINT        PRIMARY KEY,
    created_date        TIMESTAMP     NOT NULL,
    closed_date         TIMESTAMP,
    agency              TEXT,
    complaint_type      TEXT          NOT NULL,
    descriptor          TEXT,
    categorie           TEXT          NOT NULL,
    borough             TEXT,
    incident_zip        CHAR(5),
    latitude            DOUBLE PRECISION,
    longitude           DOUBLE PRECISION,
    status              TEXT,
    anomalie_cloture    BOOLEAN       NOT NULL,
    delai_resolution_h  NUMERIC(10,2),
    jour                DATE          NOT NULL,
    heure               SMALLINT      NOT NULL CHECK (heure BETWEEN 0 AND 23),
    jour_semaine        SMALLINT      NOT NULL CHECK (jour_semaine BETWEEN 0 AND 6),
    mois                DATE          NOT NULL,             -- 1er jour du mois chargé
    charge_le           TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CHECK (closed_date IS NULL OR closed_date >= created_date),
    CHECK (delai_resolution_h IS NULL OR delai_resolution_h >= 0)
);

-- Index sur les colonnes qui servent de filtre ou de regroupement dans les analyses
CREATE INDEX IF NOT EXISTS idx_demandes_mois      ON nyc311.demandes (mois);
CREATE INDEX IF NOT EXISTS idx_demandes_categorie ON nyc311.demandes (categorie, created_date);
CREATE INDEX IF NOT EXISTS idx_demandes_borough   ON nyc311.demandes (borough);

-- Journal des chargements : qui a été chargé, quand, combien
CREATE TABLE IF NOT EXISTS nyc311.chargements (
    id          INT           GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    mois        DATE          NOT NULL,
    lignes      INT           NOT NULL,
    duree_s     NUMERIC(8,2)  NOT NULL,
    charge_le   TIMESTAMPTZ   NOT NULL DEFAULT now()
);
