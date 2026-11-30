import http.client
import json
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import tableau_de_bord as T


@pytest.fixture
def serveur(monkeypatch):
    recus = []

    def changer(valeur):
        if not isinstance(valeur, (int, float)) or valeur <= 0:
            raise ValueError("montant invalide")
        recus.append(valeur)
        return float(valeur)

    monkeypatch.setattr(T, "CHANGER_OBJECTIF", changer)
    http_serveur = ThreadingHTTPServer(("127.0.0.1", 0), T._Gestionnaire)
    threading.Thread(target=http_serveur.serve_forever, daemon=True).start()
    yield http_serveur.server_port, recus
    http_serveur.shutdown()


def _envoyer(port, corps, jeton, origine=None):
    connexion = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    hote = f"127.0.0.1:{port}"
    connexion.request("POST", "/api/objectif", json.dumps(corps), {
        "Host": hote, "Origin": origine or f"http://{hote}", "X-Nkap-Token": jeton,
        "Content-Type": "application/json"})
    reponse = connexion.getresponse()
    return reponse.status, json.loads(reponse.read())


def test_objectif_modifiable_depuis_la_page_locale(serveur):
    port, recus = serveur
    connexion = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    connexion.request("GET", "/api/reglages", headers={"Host": f"127.0.0.1:{port}"})
    reglages = json.loads(connexion.getresponse().read())
    assert reglages["objectif_modifiable"] and reglages["jeton"] == T.JETON

    assert _envoyer(port, {"cible_usd": 60}, T.JETON) == (200, {
        "message": "Objectif fixé à 60.00 $ dès le prochain passage.", "cible_usd": 60.0})
    assert _envoyer(port, {"cible_usd": 60}, "mauvais")[0] == 403
    assert _envoyer(port, {"cible_usd": 60}, T.JETON, origine="http://pirate.test")[0] == 403
    assert _envoyer(port, {"cible_usd": -1}, T.JETON)[0] == 400
    assert recus == [60]
