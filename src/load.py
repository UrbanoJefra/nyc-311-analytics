"""Chargement d'un mois propre (Parquet) dans PostgreSQL, de façon idempotente.

Usage :
    python -m src.load --annee 2026 --mois 10
"""

import argparse
import io
import logging
import os
import time
from datetime import date
from pathlib import Path

import pandas as pd
import psycopg2
from dotenv import load_dotenv

from src.extract import mois_precedent

RACINE = Path(__file__).resolve().parent.parent
DOSSIER_CLEAN = RACINE / "data" / "clean" / "nyc311"
FICHIER_SCHEMA = RACINE / "sql" / "schema.sql"

# Ordre exact des colonnes envoyées à PostgreSQL (charge_le est rempli par la base)
COLONNES_TABLE = [
    "unique_key", "created_date", "closed_date", "agency", "complaint_type", "descriptor",
    "categorie", "borough", "incident_zip", "latitude", "longitude", "status",
    "anomalie_cloture", "delai_resolution_h", "jour", "heure", "jour_semaine", "mois",
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("load_311")


def connecter():
    """Connexion à partir du .env : aucun secret dans le code."""
    load_dotenv(RACINE / ".env")
    return psycopg2.connect(
        host=os.environ["DB_HOST"], port=os.environ["DB_PORT"], dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
    )


def creer_schema(conn) -> None:
    with conn, conn.cursor() as cur:
        cur.execute(FICHIER_SCHEMA.read_text(encoding="utf-8"))


def preparer(df: pd.DataFrame, debut_mois: date) -> pd.DataFrame:
    """Aligne le DataFrame sur la table : colonnes, ordre, arrondis."""
    df = df.copy()
    df["mois"] = debut_mois
    df["delai_resolution_h"] = df["delai_resolution_h"].round(2)
    return df[COLONNES_TABLE]


def copier(cur, df: pd.DataFrame) -> None:
    """COPY : le moyen le plus rapide d'insérer en masse dans PostgreSQL.

    Le DataFrame est écrit en CSV dans la mémoire puis envoyé d'un bloc,
    au lieu de faire une requête INSERT par ligne.
    """
    tampon = io.StringIO()
    df.to_csv(tampon, index=False, header=False, na_rep="\\N")
    tampon.seek(0)
    colonnes = ", ".join(COLONNES_TABLE)
    cur.copy_expert(
        f"COPY nyc311.demandes ({colonnes}) FROM STDIN WITH (FORMAT csv, NULL '\\N')", tampon
    )


def charger_mois(conn, df: pd.DataFrame, debut_mois: date) -> int:
    """Remplace le mois dans une seule transaction : tout passe, ou rien ne change."""
    depart = time.perf_counter()
    donnees = preparer(df, debut_mois)
    with conn, conn.cursor() as cur:                      # 'with conn' = COMMIT ou ROLLBACK
        cur.execute("DELETE FROM nyc311.demandes WHERE mois = %s", (debut_mois,))
        log.info("Mois %s : %d anciennes lignes supprimées", debut_mois, cur.rowcount)

        copier(cur, donnees)

        cur.execute("SELECT COUNT(*) FROM nyc311.demandes WHERE mois = %s", (debut_mois,))
        en_base = cur.fetchone()[0]
        if en_base != len(donnees):                       # lève une erreur -> ROLLBACK
            raise RuntimeError(f"{en_base} lignes en base pour {len(donnees)} envoyées")

        duree = round(time.perf_counter() - depart, 2)
        cur.execute("INSERT INTO nyc311.chargements (mois, lignes, duree_s) VALUES (%s, %s, %s)",
                    (debut_mois, en_base, duree))
    log.info("Chargement OK : %d lignes en %.2f s", en_base, duree)
    return en_base


def main(argv: list[str] | None = None) -> None:
    annee_def, mois_def = mois_precedent()
    parser = argparse.ArgumentParser(description="Chargement mensuel des demandes 311 dans PostgreSQL")
    parser.add_argument("--annee", type=int, default=annee_def)
    parser.add_argument("--mois", type=int, default=mois_def, choices=range(1, 13))
    args = parser.parse_args(argv)

    fichier = DOSSIER_CLEAN / f"mois={args.annee}-{args.mois:02d}" / "demandes.parquet"
    if not fichier.exists():
        raise FileNotFoundError(f"{fichier} introuvable : lancer d'abord src.transform")
    df = pd.read_parquet(fichier)
    log.info("Lecture : %d lignes depuis %s", len(df), fichier.name)

    conn = connecter()
    try:
        creer_schema(conn)
        charger_mois(conn, df, date(args.annee, args.mois, 1))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
