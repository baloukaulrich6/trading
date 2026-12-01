import io
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import actus_claude as A
import config as C

RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Fed's Collins warns inflation is broadening</title><pubDate>Fri, 13 Nov 2026 18:33:00 GMT</pubDate></item>
<item><title>Gold struggles below $3,900</title><pubDate>mauvaise date</pubDate></item>
<item><title></title></item>
</channel></rss>"""


class _Reponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_lecture_du_flux():
    titres = A.lire_flux("https://exemple.test/rss", ouvrir=lambda requete, timeout: _Reponse(RSS))
    assert titres == [{"titre": "Fed's Collins warns inflation is broadening", "date": "2026-11-13T18:33:00+00:00"},
                      {"titre": "Gold struggles below $3,900", "date": ""}]
    piege = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "x">]><rss></rss>'
    with pytest.raises(ValueError):
        A.lire_flux("https://exemple.test/rss", ouvrir=lambda requete, timeout: _Reponse(piege))


def test_lecture_de_l_avis():
    avis = A.lire_avis('```json\n{"resume":"Fed agressive","marches":[{"marche":"EURUSD","biais":"baissier",'
                       '"raison":"dollar fort"},{"marche":"INCONNU","biais":"haussier","raison":"x"},'
                       '{"marche":"XAUUSD","biais":"achat","raison":"x"}],"prudence":["CPI US"]}\n```',
                       ["EURUSD", "XAUUSD"])
    assert avis == {"resume": "Fed agressive", "marches": [{"marche": "EURUSD", "biais": "baissier",
                                                            "raison": "dollar fort"}], "prudence": ["CPI US"]}
    with pytest.raises(A.ErreurAvis):
        A.lire_avis("pas du json", ["EURUSD"])


def test_contexte_par_creneau(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "CLAUDE_ACTIF", True)
    monkeypatch.setattr(C, "ANTHROPIC_API_KEY", "cle-de-test")
    appels = []

    def analyser(titres, marches):
        appels.append(marches)
        return {"resume": "Contexte calme", "marches": [], "prudence": []}

    contexte = A.ContexteActus(tmp_path / "a.db", heures=4, lire=lambda url: [{"titre": "x", "date": ""}],
                               analyser_titres=analyser)
    instant = datetime(2026, 12, 2, 13, 5, tzinfo=UTC)
    contexte.demarrer(instant, ["EURUSD"], attendre=True)
    contexte.demarrer(instant.replace(hour=14), ["EURUSD"], attendre=True)
    assert len(appels) == 1, "un seul appel par créneau de 4 h"
    assert contexte.dernier()["resume"] == "Contexte calme"

    def en_panne(url):
        raise OSError("réseau")

    lecteur = [en_panne]
    autre = A.ContexteActus(tmp_path / "a.db", heures=4, lire=lambda url: lecteur[0](url), analyser_titres=analyser)
    autre.demarrer(instant.replace(hour=17), ["EURUSD"], attendre=True)
    assert autre.dernier() == {"creneau": "2026-12-02T16:00:00+00:00", "statut": "indisponible", "erreur": "OSError"}
    lecteur[0] = lambda url: [{"titre": "x", "date": ""}]
    autre.demarrer(instant.replace(hour=17, minute=20), ["EURUSD"], attendre=True)
    assert autre.dernier()["statut"] == "indisponible", "pas de nouvel essai avant 30 minutes"
    autre.demarrer(instant.replace(hour=17, minute=40), ["EURUSD"], attendre=True)
    assert autre.dernier()["statut"] == "disponible", "nouvel essai après 30 minutes"
    assert len(appels) == 2
    autre.demarrer(instant.replace(hour=18, minute=40), ["EURUSD"], attendre=True)
    assert len(appels) == 2, "créneau réussi : plus d'appel"

    monkeypatch.setattr(C, "ANTHROPIC_API_KEY", "")
    assert not A.ContexteActus(tmp_path / "b.db").actif(), "sans clé : rien n'est appelé"
