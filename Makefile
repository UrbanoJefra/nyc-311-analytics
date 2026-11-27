# Raccourcis du projet : `make <cible>`
PYTHON ?= python

.PHONY: install test pipeline rattrapage analyses

install:      ## installe les dépendances
	$(PYTHON) -m pip install -r requirements.txt

test:         ## lance les tests
	$(PYTHON) -m pytest -q

pipeline:     ## retraite les 2 derniers mois terminés
	$(PYTHON) -m src.pipeline

rattrapage:   ## ex. : make rattrapage DEPUIS=2026-01 JUSQUA=2026-10
	$(PYTHON) -m src.pipeline --depuis $(DEPUIS) --jusqua $(JUSQUA)

analyses:     ## recrée les vues et affiche le résumé
	$(PYTHON) -m src.analyses
