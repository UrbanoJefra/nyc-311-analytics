"""Extraction des demandes 311 de New York, un mois à la fois, vers la zone brute.

Usage :
    python -m src.extract --annee 2026 --mois 10
"""

import argparse
import json
import logging
import os
import shutil
import time
from datetime import date, datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

# --- Configuration ----------------------------------------------------------
RACINE = Path(__file__).resolve().parent.parent
DOSSIER_RAW = RACINE / "data" / "raw" / "nyc311"

URL = "https://data.cityofnewyork.us/resource/erm2-nwe9.json"
COLONNES = (
    "unique_key,created_date,closed_date,agency,complaint_type,descriptor,"
    "borough,incident_zip,latitude,longitude,status"
)
TAILLE_PAGE = 50_000
CODES_A_REESSAYER = {429, 500, 502, 503, 504}

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("extract_311")


# --- Accès à l'API ----------------------------------------------------------
def creer_session() -> requests.Session:
    """Session HTTP réutilisée ; ajoute le jeton d'application s'il existe dans .env."""
    load_dotenv(RACINE / ".env")
    session = requests.Session()
    jeton = os.getenv("NYC_APP_TOKEN")
    if jeton:
        session.headers["X-App-Token"] = jeton
    else:
        log.warning("Pas de NYC_APP_TOKEN : l'API limitera plus vite le nombre d'appels")
    return session


def appeler_api(session: requests.Session, params: dict, tentatives: int = 5) -> list:
    """Appelle l'API et renvoie la liste JSON ; réessaie avec backoff exponentiel."""
    for essai in range(1, tentatives + 1):
        try:
            reponse = session.get(URL, params=params, timeout=120)
        except requests.RequestException as erreur:
            code, detail = None, str(erreur)
        else:
            if reponse.status_code == 200:
                return reponse.json()
            if reponse.status_code not in CODES_A_REESSAYER:
                reponse.raise_for_status()  # 400, 403... : inutile de réessayer
            code, detail = reponse.status_code, reponse.text[:200]

        if essai == tentatives:
            raise RuntimeError(f"Échec après {tentatives} tentatives ({code}) : {detail}")
        attente = 2 ** essai
        log.warning("Tentative %d/%d échouée (%s), nouvel essai dans %ds",
                    essai, tentatives, code or "réseau", attente)
        time.sleep(attente)


# --- Logique d'extraction ---------------------------------------------------
def bornes_mois(annee: int, mois: int) -> tuple[str, str]:
    """Intervalle [début, fin[ du mois, au format attendu par l'API."""
    debut = date(annee, mois, 1)
    fin = date(annee + 1, 1, 1) if mois == 12 else date(annee, mois + 1, 1)
    return f"{debut}T00:00:00", f"{fin}T00:00:00"


def filtre_periode(debut: str, fin: str) -> str:
    return f"created_date >= '{debut}' AND created_date < '{fin}'"


def compter(session: requests.Session, debut: str, fin: str) -> int:
    """Nombre de lignes que l'API annonce pour la période."""
    resultat = appeler_api(session, {"$select": "count(*) AS n",
                                     "$where": filtre_periode(debut, fin)})
    return int(resultat[0]["n"])


def extraire_mois(session: requests.Session, annee: int, mois: int) -> tuple[int, int]:
    """Télécharge un mois page par page dans data/raw/nyc311/mois=AAAA-MM/.

    On écrit d'abord dans un dossier temporaire, puis on remplace l'ancien dossier :
    relancer le script donne toujours le même résultat (idempotence), et une
    extraction interrompue ne laisse jamais un mois à moitié rempli.
    Renvoie (lignes reçues, nombre de pages).
    """
    debut, fin = bornes_mois(annee, mois)
    dossier = DOSSIER_RAW / f"mois={annee}-{mois:02d}"
    dossier_tmp = dossier.with_name(dossier.name + ".tmp")
    shutil.rmtree(dossier_tmp, ignore_errors=True)
    dossier_tmp.mkdir(parents=True)

    total, page = 0, 0
    while True:
        lignes = appeler_api(session, {
            "$select": COLONNES,
            "$where": filtre_periode(debut, fin),
            "$order": "unique_key",          # tri stable : pagination sans trou ni doublon
            "$limit": TAILLE_PAGE,
            "$offset": page * TAILLE_PAGE,
        })
        if not lignes:
            break
        fichier = dossier_tmp / f"page_{page:04d}.json"
        fichier.write_text(json.dumps(lignes), encoding="utf-8")
        total += len(lignes)
        log.info("Page %d : %d lignes (cumul %d)", page, len(lignes), total)
        page += 1
        if len(lignes) < TAILLE_PAGE:
            break

    shutil.rmtree(dossier, ignore_errors=True)
    dossier_tmp.rename(dossier)
    return total, page


def ecrire_manifeste(annee: int, mois: int, annoncees: int, recues: int, pages: int) -> None:
    """Trace de l'extraction : quoi, quand, combien. Indispensable pour auditer."""
    dossier = DOSSIER_RAW / f"mois={annee}-{mois:02d}"
    manifeste = {
        "source": URL,
        "periode": f"{annee}-{mois:02d}",
        "extrait_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "lignes_annoncees": annoncees,
        "lignes_recues": recues,
        "pages": pages,
    }
    (dossier / "_manifeste.json").write_text(json.dumps(manifeste, indent=2), encoding="utf-8")


# --- Orchestration ----------------------------------------------------------
def mois_precedent() -> tuple[int, int]:
    aujourd_hui = date.today()
    return (aujourd_hui.year - 1, 12) if aujourd_hui.month == 1 else (aujourd_hui.year, aujourd_hui.month - 1)


def main(argv: list[str] | None = None) -> None:
    annee_def, mois_def = mois_precedent()
    parser = argparse.ArgumentParser(description="Extraction mensuelle des demandes 311")
    parser.add_argument("--annee", type=int, default=annee_def)
    parser.add_argument("--mois", type=int, default=mois_def, choices=range(1, 13))
    args = parser.parse_args(argv)

    session = creer_session()
    debut, fin = bornes_mois(args.annee, args.mois)
    log.info("Extraction 311 du %s au %s (exclu)", debut, fin)

    annoncees = compter(session, debut, fin)
    log.info("L'API annonce %d lignes", annoncees)

    recues, pages = extraire_mois(session, args.annee, args.mois)
    ecrire_manifeste(args.annee, args.mois, annoncees, recues, pages)

    if recues != annoncees:
        raise RuntimeError(f"Incomplet : {recues} reçues pour {annoncees} annoncées")
    log.info("Extraction complète : %d lignes en %d fichiers", recues, pages)


if __name__ == "__main__":
    main()
