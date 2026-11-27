import json

import pandas as pd
import pytest

import src.transform as tr


def ligne(**kw):
    base = {"unique_key": "1", "created_date": "2026-10-05T10:00:00.000",
            "closed_date": "2026-10-05T14:30:00.000", "agency": "NYPD",
            "complaint_type": "Noise - Residential", "descriptor": "Loud Music",
            "borough": "BROOKLYN", "incident_zip": "11201",
            "latitude": "40.69", "longitude": "-73.99", "status": "Closed"}
    base.update(kw)
    return {k: v for k, v in base.items() if v is not None}  # champ absent, comme l'API


def test_champ_absent_devient_nan():
    df = tr.nettoyer(pd.DataFrame([ligne(closed_date=None)]).reindex(columns=tr.COLONNES))
    assert pd.isna(df.loc[0, "closed_date"]) and pd.isna(df.loc[0, "delai_resolution_h"])


def test_delai_en_heures():
    df = tr.nettoyer(pd.DataFrame([ligne()]).reindex(columns=tr.COLONNES))
    assert df.loc[0, "delai_resolution_h"] == 4.5


def test_cloture_avant_creation_signalee_pas_rejetee():
    df = tr.nettoyer(pd.DataFrame([ligne(closed_date="2026-10-01T00:00:00.000")]).reindex(columns=tr.COLONNES))
    propres, rejets = tr.valider(df)
    assert len(propres) == 1 and propres.iloc[0]["anomalie_cloture"]
    assert pd.isna(propres.iloc[0]["delai_resolution_h"])


@pytest.mark.parametrize("brut,attendu", [("10014-1234", "10014"), ("N/A", None), ("11201", "11201")])
def test_code_postal(brut, attendu):
    df = tr.nettoyer(pd.DataFrame([ligne(incident_zip=brut)]).reindex(columns=tr.COLONNES))
    valeur = df.loc[0, "incident_zip"]
    assert (pd.isna(valeur) and attendu is None) or valeur == attendu


def test_coordonnees_hors_new_york_effacees():
    df = tr.nettoyer(pd.DataFrame([ligne(latitude="0", longitude="0")]).reindex(columns=tr.COLONNES))
    assert pd.isna(df.loc[0, "latitude"])


def test_categories():
    types = pd.Series(["Noise - Street/Sidewalk", "HEAT/HOT WATER", "Illegal Parking", "Dirty Condition", "Lost Property"])
    assert list(tr.categoriser(types)) == ["Bruit", "Logement", "Voirie et stationnement", "Propreté", "Autre"]


def test_bout_en_bout(tmp_path, monkeypatch):
    for nom, d in {"DOSSIER_RAW": "raw", "DOSSIER_CLEAN": "clean", "DOSSIER_REJETS": "rej"}.items():
        monkeypatch.setattr(tr, nom, tmp_path / d)
    dossier = tmp_path / "raw" / "mois=2026-10"
    dossier.mkdir(parents=True)
    pages = [[ligne(unique_key="1"), ligne(unique_key="2", borough="Unspecified")],
             [ligne(unique_key="2"), ligne(unique_key="3", created_date="pas une date")]]
    for i, p in enumerate(pages):
        (dossier / f"page_{i:04d}.json").write_text(json.dumps(p))
    tr.main(["--annee", "2026", "--mois", "10"])
    propres = pd.read_parquet(tmp_path / "clean" / "mois=2026-10" / "demandes.parquet")
    rejets = pd.read_parquet(tmp_path / "rej" / "mois=2026-10" / "rejets.parquet")
    assert sorted(propres["unique_key"]) == [1, 2]
    assert set(rejets["raison"]) == {"doublon d'identifiant", "date de création illisible"}
    assert propres["created_date"].dtype.kind == "M"   # le type date est conservé par Parquet


def test_colonne_absente_de_tout_le_mois(tmp_path):
    (tmp_path / "page_0000.json").write_text(json.dumps([ligne(descriptor=None), ligne(unique_key="2", descriptor=None)]))
    df = tr.nettoyer(tr.lire_mois(tmp_path))   # ne doit pas planter
    assert df["descriptor"].isna().all()
