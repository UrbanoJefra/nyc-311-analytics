"""Orchestrateur : enchaîne extraction -> nettoyage -> chargement pour plusieurs mois,
puis met à jour les vues d'analyse.

Par défaut, il retraite une fenêtre glissante des 2 derniers mois terminés, car les
demandes récentes continuent d'être clôturées après coup.

Usage :
    python -m src.pipeline                          # fenêtre glissante (2 derniers mois)
    python -m src.pipeline --fenetre 3              # 3 derniers mois
    python -m src.pipeline --depuis 2026-01 --jusqua 2026-10   # rattrapage (backfill)
"""

import argparse
import logging
import sys
import time
from datetime import date

from src import analyses, extract, load, transform

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("pipeline_311")


def lire_mois(texte: str) -> date:
    """'2026-10' -> date(2026, 10, 1) ; message clair si le format est faux."""
    try:
        annee, mois = map(int, texte.split("-"))
        return date(annee, mois, 1)
    except ValueError:
        raise argparse.ArgumentTypeError(f"Mois invalide : {texte!r} (attendu AAAA-MM)")


def mois_entre(debut: date, fin: date) -> list[date]:
    """Tous les premiers jours de mois de debut à fin inclus."""
    if debut > fin:
        raise ValueError("--depuis doit être antérieur ou égal à --jusqua")
    resultat, courant = [], debut
    while courant <= fin:
        resultat.append(courant)
        courant = date(courant.year + (courant.month == 12), courant.month % 12 + 1, 1)
    return resultat


def fenetre_glissante(nb_mois: int, aujourd_hui: date | None = None) -> list[date]:
    """Les nb_mois derniers mois TERMINÉS (le mois en cours est exclu)."""
    aujourd_hui = aujourd_hui or date.today()
    fin = date(aujourd_hui.year - (aujourd_hui.month == 1), (aujourd_hui.month - 2) % 12 + 1, 1)
    debut = fin
    for _ in range(nb_mois - 1):
        debut = date(debut.year - (debut.month == 1), (debut.month - 2) % 12 + 1, 1)
    return mois_entre(debut, fin)


def traiter_mois(m: date) -> None:
    args = ["--annee", str(m.year), "--mois", str(m.month)]
    for nom, etape in [("extraction", extract), ("nettoyage", transform), ("chargement", load)]:
        log.info("[%s] %s", m.strftime("%Y-%m"), nom)
        etape.main(args)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pipeline complet NYC 311")
    parser.add_argument("--fenetre", type=int, default=2, help="nombre de mois terminés à retraiter")
    parser.add_argument("--depuis", type=lire_mois, help="premier mois AAAA-MM (rattrapage)")
    parser.add_argument("--jusqua", type=lire_mois, help="dernier mois AAAA-MM (rattrapage)")
    args = parser.parse_args(argv)

    if args.depuis or args.jusqua:
        if not (args.depuis and args.jusqua):
            parser.error("--depuis et --jusqua vont ensemble")
        liste = mois_entre(args.depuis, args.jusqua)
    else:
        liste = fenetre_glissante(args.fenetre)

    log.info("Pipeline démarré pour %d mois : %s", len(liste), ", ".join(m.strftime("%Y-%m") for m in liste))
    depart, echecs = time.perf_counter(), []

    for m in liste:
        try:
            traiter_mois(m)
        except Exception:
            # Un mois en échec n'empêche pas de traiter les autres ; il est signalé à la fin.
            log.exception("[%s] ÉCHEC", m.strftime("%Y-%m"))
            echecs.append(m.strftime("%Y-%m"))

    if len(echecs) < len(liste):
        analyses.main()   # les vues reflètent ce qui a réussi

    duree = time.perf_counter() - depart
    if echecs:
        log.error("Pipeline terminé en %.0f s avec %d échec(s) : %s", duree, len(echecs), ", ".join(echecs))
        return 1          # code de sortie non nul : cron ou Airflow sauront que ça a échoué
    log.info("Pipeline terminé avec succès en %.0f s", duree)
    return 0


if __name__ == "__main__":
    sys.exit(main())
