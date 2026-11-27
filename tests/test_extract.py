import json

import pytest

import src.extract as ex


def test_bornes_mois_decembre_passe_a_l_annee_suivante():
    assert ex.bornes_mois(2026, 12) == ("2026-12-01T00:00:00", "2027-01-01T00:00:00")


def faux_api(nb_lignes):
    """Simule l'API : renvoie des pages selon $offset/$limit, et le count."""
    donnees = [{"unique_key": str(i)} for i in range(nb_lignes)]

    def appeler(session, params, tentatives=5):
        if params["$select"].startswith("count"):
            return [{"n": str(nb_lignes)}]
        o, l = params["$offset"], params["$limit"]
        return donnees[o:o + l]
    return appeler


@pytest.fixture
def dossier_temporaire(tmp_path, monkeypatch):
    monkeypatch.setattr(ex, "DOSSIER_RAW", tmp_path)
    monkeypatch.setattr(ex, "TAILLE_PAGE", 10)
    return tmp_path


def test_pagination_complete_et_sans_doublon(dossier_temporaire, monkeypatch):
    monkeypatch.setattr(ex, "appeler_api", faux_api(25))
    recues, pages = ex.extraire_mois(None, 2026, 10)
    assert (recues, pages) == (25, 3)
    cles = []
    for f in sorted((dossier_temporaire / "mois=2026-10").glob("page_*.json")):
        cles += [l["unique_key"] for l in json.loads(f.read_text())]
    assert len(cles) == len(set(cles)) == 25


def test_relancer_ne_cree_pas_de_fichiers_en_trop(dossier_temporaire, monkeypatch):
    monkeypatch.setattr(ex, "appeler_api", faux_api(25))
    ex.extraire_mois(None, 2026, 10)
    monkeypatch.setattr(ex, "appeler_api", faux_api(15))
    ex.extraire_mois(None, 2026, 10)
    assert len(list((dossier_temporaire / "mois=2026-10").glob("page_*.json"))) == 2


def test_main_echoue_si_incomplet(dossier_temporaire, monkeypatch):
    def api_menteuse(session, params, tentatives=5):
        if params["$select"].startswith("count"):
            return [{"n": "30"}]
        return faux_api(25)(session, params)
    monkeypatch.setattr(ex, "appeler_api", api_menteuse)
    monkeypatch.setattr(ex, "creer_session", lambda: None)
    with pytest.raises(RuntimeError, match="Incomplet"):
        ex.main(["--annee", "2026", "--mois", "10"])


class FausseReponse:
    def __init__(self, code, contenu=None):
        self.status_code, self._contenu, self.text = code, contenu, "erreur"

    def json(self):
        return self._contenu

    def raise_for_status(self):
        raise RuntimeError(f"HTTP {self.status_code}")


class FausseSession:
    def __init__(self, reponses):
        self.reponses, self.appels = list(reponses), 0

    def get(self, *a, **k):
        self.appels += 1
        return self.reponses.pop(0)


def test_reessaie_apres_429_puis_reussit(monkeypatch):
    monkeypatch.setattr(ex.time, "sleep", lambda s: None)
    session = FausseSession([FausseReponse(429), FausseReponse(503), FausseReponse(200, [{"a": 1}])])
    assert ex.appeler_api(session, {}) == [{"a": 1}]
    assert session.appels == 3


def test_ne_reessaie_pas_une_erreur_400(monkeypatch):
    monkeypatch.setattr(ex.time, "sleep", lambda s: None)
    session = FausseSession([FausseReponse(400)])
    with pytest.raises(RuntimeError, match="HTTP 400"):
        ex.appeler_api(session, {})
    assert session.appels == 1
