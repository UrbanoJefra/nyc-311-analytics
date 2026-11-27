"""Crée les vues d'analyse et affiche un résumé des résultats.

Usage :
    python -m src.analyses
"""

import logging
from pathlib import Path

import pandas as pd

from src.load import connecter

RACINE = Path(__file__).resolve().parent.parent
FICHIER_VUES = RACINE / "sql" / "vues.sql"

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("analyses_311")

RESUMES = {
    "Évolution mensuelle (3 derniers mois)":
        "SELECT * FROM nyc311.v_volume_mensuel "
        "WHERE mois >= (SELECT MAX(mois) FROM nyc311.demandes) - INTERVAL '2 months' "
        "ORDER BY mois, demandes DESC",
    "Délais de résolution par catégorie":
        "SELECT * FROM nyc311.v_delais_resolution ORDER BY delai_median_h DESC",
    "Pic du bruit (5 créneaux les plus chargés)":
        "SELECT jour_nom, heure, demandes FROM nyc311.v_bruit_heure_jour ORDER BY demandes DESC LIMIT 5",
    "Couverture des données":
        "SELECT * FROM nyc311.v_qualite_mensuelle ORDER BY mois",
}


def main() -> None:
    conn = connecter()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(FICHIER_VUES.read_text(encoding="utf-8"))
        log.info("Vues d'analyse créées ou mises à jour")
        pd.set_option("display.width", 160)
        for titre, requete in RESUMES.items():
            with conn.cursor() as cur:
                cur.execute(requete)
                resultat = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
            print(f"\n=== {titre} ===")
            print(resultat.to_string(index=False))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
