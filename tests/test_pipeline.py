from datetime import date

import pytest

import src.pipeline as pl


def test_mois_entre_traverse_l_annee():
    assert pl.mois_entre(date(2026, 11, 1), date(2027, 2, 1)) == [
        date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1), date(2027, 2, 1)]


def test_fenetre_glissante_exclut_le_mois_en_cours():
    assert pl.fenetre_glissante(2, date(2026, 11, 25)) == [date(2026, 9, 1), date(2026, 10, 1)]


def test_fenetre_glissante_en_janvier():
    assert pl.fenetre_glissante(2, date(2027, 1, 10)) == [date(2026, 11, 1), date(2026, 12, 1)]


def test_mois_invalide():
    with pytest.raises(Exception):
        pl.lire_mois("octobre")


def test_un_mois_en_echec_n_arrete_pas_les_autres(monkeypatch):
    traites = []

    def faux_traitement(m):
        if m.month == 9:
            raise RuntimeError("API en panne")
        traites.append(m.month)

    monkeypatch.setattr(pl, "traiter_mois", faux_traitement)
    monkeypatch.setattr(pl.analyses, "main", lambda: None)
    code = pl.main(["--depuis", "2026-08", "--jusqua", "2026-10"])
    assert traites == [8, 10]
    assert code == 1
