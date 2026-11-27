"""Nettoyage d'un mois de demandes 311 : JSON brut -> Parquet propre + rejets.

Usage :
    python -m src.transform --annee 2026 --mois 10
"""

import argparse
import json
import logging
from pathlib import Path

import pandas as pd

from src.extract import mois_precedent

# --- Configuration ----------------------------------------------------------
RACINE = Path(__file__).resolve().parent.parent
DOSSIER_RAW = RACINE / "data" / "raw" / "nyc311"
DOSSIER_CLEAN = RACINE / "data" / "clean" / "nyc311"
DOSSIER_REJETS = RACINE / "data" / "rejected" / "nyc311"

COLONNES = ["unique_key", "created_date", "closed_date", "agency", "complaint_type",
            "descriptor", "borough", "incident_zip", "latitude", "longitude", "status"]

ARRONDISSEMENTS = {"MANHATTAN": "Manhattan", "BROOKLYN": "Brooklyn", "QUEENS": "Queens",
                   "BRONX": "Bronx", "STATEN ISLAND": "Staten Island"}

# Cadre géographique de New York : au-delà, la coordonnée est fausse.
LAT_MIN, LAT_MAX = 40.45, 40.95
LON_MIN, LON_MAX = -74.30, -73.65

# Regroupement métier des centaines de types de plaintes (mots-clés, ordre = priorité).
CATEGORIES = [
    ("Bruit", r"noise"),
    ("Logement", r"heat|hot water|plumbing|unsanitary|paint|plaster|water leak|mold|"
                 r"door/window|electric|elevator|flooring|appliance"),
    ("Propreté", r"dirty|dumping|collection|sanitation|litter|rodent|graffiti|waste|trash"),
    ("Voirie et stationnement", r"parking|vehicle|driveway|traffic|street|sidewalk|pothole"),
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("transform_311")


# --- 1. Lire --------------------------------------------------------------
def lire_mois(dossier: Path) -> pd.DataFrame:
    """Assemble toutes les pages du mois. Les champs absents du JSON deviennent NaN."""
    pages = sorted(dossier.glob("page_*.json"))
    if not pages:
        raise FileNotFoundError(f"Aucune page brute dans {dossier} : lancer d'abord src.extract")
    lignes = [ligne for p in pages for ligne in json.loads(p.read_text(encoding="utf-8"))]
    # reindex garantit les 11 colonnes ; "string" évite qu'une colonne entièrement vide
    # soit devinée comme numérique (ce qui ferait planter le nettoyage du texte)
    df = pd.DataFrame(lignes).reindex(columns=COLONNES).astype("string")
    log.info("Lecture : %d lignes depuis %d pages", len(df), len(pages))
    return df


# --- 2. Nettoyer ----------------------------------------------------------
def categoriser(types: pd.Series) -> pd.Series:
    resultat = pd.Series("Autre", index=types.index)
    deja = pd.Series(False, index=types.index)
    for nom, motif in CATEGORIES:
        correspond = types.str.contains(motif, case=False, regex=True, na=False) & ~deja
        resultat[correspond] = nom
        deja |= correspond
    return resultat


def nettoyer(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    # Identifiant et dates
    df["unique_key"] = pd.to_numeric(df["unique_key"], errors="coerce").astype("Int64")
    for col in ["created_date", "closed_date"]:
        df[col] = pd.to_datetime(df[col], format="%Y-%m-%dT%H:%M:%S.%f", errors="coerce")

    # Une clôture avant la création est impossible : on la signale et on l'écarte du calcul
    clot_invalide = df["closed_date"].notna() & (df["closed_date"] < df["created_date"])
    df["anomalie_cloture"] = clot_invalide
    df.loc[clot_invalide, "closed_date"] = pd.NaT

    df["delai_resolution_h"] = (df["closed_date"] - df["created_date"]).dt.total_seconds() / 3600

    # Texte
    for col in ["agency", "complaint_type", "descriptor", "status"]:
        df[col] = df[col].str.strip()
    df["borough"] = df["borough"].str.strip().str.upper().map(ARRONDISSEMENTS)  # 'Unspecified' -> NaN
    df["categorie"] = categoriser(df["complaint_type"])

    # Code postal : 5 chiffres (on coupe les ZIP+4 du type 10014-1234), sinon NaN
    df["incident_zip"] = df["incident_zip"].str.strip().str.extract(r"^(\d{5})")[0]

    # Coordonnées : numériques et dans New York, sinon NaN
    df["latitude"] = pd.to_numeric(df["latitude"], errors="coerce")
    df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
    hors_ville = ~(df["latitude"].between(LAT_MIN, LAT_MAX) & df["longitude"].between(LON_MIN, LON_MAX))
    df.loc[hors_ville, ["latitude", "longitude"]] = pd.NA

    # Colonnes de date pratiques pour l'analyse
    df["jour"] = df["created_date"].dt.date
    df["heure"] = df["created_date"].dt.hour
    df["jour_semaine"] = df["created_date"].dt.dayofweek  # 0 = lundi
    return df


# --- 3. Valider -----------------------------------------------------------
def valider(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rejette seulement ce qui rend la ligne inutilisable ; le reste est conservé et signalé."""
    regles = {
        "identifiant manquant": df["unique_key"].isna(),
        "date de création illisible": df["created_date"].isna(),
        "type de plainte manquant": df["complaint_type"].fillna("").eq(""),
    }
    df = df.copy()
    df["raison"] = None
    for raison, masque in regles.items():
        df.loc[masque & df["raison"].isna(), "raison"] = raison

    # Doublons sur l'identifiant : on garde la première occurrence
    doublon = df["unique_key"].notna() & df.duplicated("unique_key", keep="first")
    df.loc[doublon & df["raison"].isna(), "raison"] = "doublon d'identifiant"

    rejets = df[df["raison"].notna()]
    propres = df[df["raison"].isna()].drop(columns="raison")
    for raison, nb in rejets["raison"].value_counts().items():
        log.warning("Rejet : %d ligne(s) -> %s", nb, raison)
    return propres, rejets


def rapport_qualite(propres: pd.DataFrame) -> None:
    """Ce qui est conservé mais incomplet : utile pour interpréter les analyses."""
    n = len(propres)
    if n == 0:
        return
    for libelle, nb in {
        "sans arrondissement": propres["borough"].isna().sum(),
        "sans coordonnées valides": propres["latitude"].isna().sum(),
        "sans code postal valide": propres["incident_zip"].isna().sum(),
        "non clôturées": propres["closed_date"].isna().sum(),
        "clôture antérieure à la création": propres["anomalie_cloture"].sum(),
    }.items():
        log.info("Qualité : %d lignes %s (%.1f %%)", nb, libelle, 100 * nb / n)


# --- 4. Écrire ------------------------------------------------------------
def ecrire(propres: pd.DataFrame, rejets: pd.DataFrame, annee: int, mois: int) -> Path:
    """Un fichier Parquet par mois : relancer le mois remplace le fichier (idempotent)."""
    partition = f"mois={annee}-{mois:02d}"
    (DOSSIER_CLEAN / partition).mkdir(parents=True, exist_ok=True)
    (DOSSIER_REJETS / partition).mkdir(parents=True, exist_ok=True)
    chemin = DOSSIER_CLEAN / partition / "demandes.parquet"
    propres.to_parquet(chemin, index=False)
    rejets.to_parquet(DOSSIER_REJETS / partition / "rejets.parquet", index=False)
    log.info("Écriture : %d lignes propres -> %s", len(propres), chemin)
    return chemin


# --- Orchestration --------------------------------------------------------
def main(argv: list[str] | None = None) -> None:
    annee_def, mois_def = mois_precedent()
    parser = argparse.ArgumentParser(description="Nettoyage mensuel des demandes 311")
    parser.add_argument("--annee", type=int, default=annee_def)
    parser.add_argument("--mois", type=int, default=mois_def, choices=range(1, 13))
    args = parser.parse_args(argv)

    brut = lire_mois(DOSSIER_RAW / f"mois={args.annee}-{args.mois:02d}")
    propres, rejets = valider(nettoyer(brut))

    assert len(brut) == len(propres) + len(rejets), "Des lignes ont disparu !"
    assert propres["unique_key"].is_unique, "Identifiant en double dans les données propres"
    log.info("Contrôles OK : %d = %d propres + %d rejets", len(brut), len(propres), len(rejets))

    rapport_qualite(propres)
    ecrire(propres, rejets, args.annee, args.mois)


if __name__ == "__main__":
    main()
