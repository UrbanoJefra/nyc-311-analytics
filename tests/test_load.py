"""Tests d'intégration : nécessitent un PostgreSQL accessible (sinon ignorés)."""

from datetime import date

import pandas as pd
import pytest

import src.load as ld


@pytest.fixture
def conn():
    try:
        c = ld.connecter()
    except Exception:
        pytest.skip("PostgreSQL non disponible")
    with c, c.cursor() as cur:
        cur.execute("DROP SCHEMA IF EXISTS nyc311 CASCADE")
    ld.creer_schema(c)
    yield c
    c.close()


def demandes(n, debut=0):
    cree = pd.Timestamp("2026-10-05 10:00")
    return pd.DataFrame({
        "unique_key": pd.array(range(debut, debut + n), dtype="Int64"),
        "created_date": [cree] * n, "closed_date": [cree + pd.Timedelta(hours=3)] * n,
        "agency": "NYPD", "complaint_type": "Noise - Residential", "descriptor": None,
        "categorie": "Bruit", "borough": "Brooklyn", "incident_zip": "11201",
        "latitude": 40.69, "longitude": -73.99, "status": "Closed",
        "anomalie_cloture": False, "delai_resolution_h": 3.0,
        "jour": cree.date(), "heure": 10, "jour_semaine": 0,
    })


def compter(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM nyc311.demandes")
        return cur.fetchone()[0]


def test_recharger_un_mois_ne_double_pas(conn):
    ld.charger_mois(conn, demandes(100), date(2026, 10, 1))
    ld.charger_mois(conn, demandes(100), date(2026, 10, 1))
    assert compter(conn) == 100


def test_echec_en_cours_de_route_ne_touche_pas_aux_anciennes_donnees(conn):
    ld.charger_mois(conn, demandes(100), date(2026, 10, 1))
    mauvais = demandes(50)
    mauvais.loc[10, "heure"] = 99                    # viole le CHECK : COPY échoue
    with pytest.raises(Exception):
        ld.charger_mois(conn, mauvais, date(2026, 10, 1))
    assert compter(conn) == 100                      # ROLLBACK : rien n'a changé


def test_les_mois_sont_independants(conn):
    ld.charger_mois(conn, demandes(100), date(2026, 10, 1))
    ld.charger_mois(conn, demandes(40, debut=1000), date(2026, 11, 1))
    ld.charger_mois(conn, demandes(30), date(2026, 10, 1))
    assert compter(conn) == 70


def test_evolution_non_calculee_si_un_mois_manque(conn):
    from pathlib import Path
    ld.charger_mois(conn, demandes(100), date(2026, 8, 1))
    ld.charger_mois(conn, demandes(50, debut=1000), date(2026, 10, 1))   # septembre absent
    with conn, conn.cursor() as cur:
        cur.execute((Path(ld.RACINE) / "sql" / "vues.sql").read_text())
        cur.execute("SELECT evolution_pct FROM nyc311.v_volume_mensuel WHERE mois = '2026-10-01'")
        assert cur.fetchone()[0] is None
