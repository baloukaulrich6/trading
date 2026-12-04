import http.client
import json
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import config as C
import tableau_de_bord as T
from reglages_robot import ReglagesRobot, lire_bascule

DOUALA = timezone(timedelta(hours=1))


@pytest.fixture
def reglages(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "PERIODE", "M30")
    monkeypatch.delenv("NKAP_BASCULE", raising=False)
    return ReglagesRobot(tmp_path / "a.db")


def test_lecture_de_la_bascule():
    assert lire_bascule("17:30=M15") == {"actif": True, "heure": "17:30", "periode": "M15"}
    assert lire_bascule("9:05 = h1") == {"actif": True, "heure": "09:05", "periode": "H1"}
    assert lire_bascule("non")["actif"] is False
    for invalide in ("17h30=M15", "25:00=M15", "17:30=M5"):
        with pytest.raises(ValueError):
            lire_bascule(invalide)


def test_bascule_de_17h30_puis_choix_manuel(reglages, tmp_path):
    jour = datetime(2026, 12, 4, 17, 29, tzinfo=DOUALA)
    assert reglages.appliquer(jour) is None and C.PERIODE == "M30", "avant 17 h 30"
    assert reglages.appliquer(jour.replace(minute=31)) == "M15" and C.PERIODE == "M15"
    reglages.changer_periode("h1")
    assert reglages.appliquer(jour.replace(hour=20)) is None and C.PERIODE == "H1", "le choix manuel tient"
    assert ReglagesRobot(tmp_path / "a.db").etat()["periode"] == "H1", "conservé après redémarrage"
    assert reglages.appliquer(jour + timedelta(days=1, minutes=2)) == "M15", "nouvelle bascule le lendemain"
    reglages.changer_bascule({"actif": False, "heure": "17:30", "periode": "M15"})
    reglages.changer_periode("D1")
    assert reglages.appliquer(jour + timedelta(days=2, minutes=2)) is None and C.PERIODE == "D1"
    with pytest.raises(ValueError):
        reglages.changer_periode("M1")


def test_points_d_acces_du_tableau(reglages, monkeypatch):
    monkeypatch.setattr(T, "REGLAGES_ROBOT", reglages)
    serveur = ThreadingHTTPServer(("127.0.0.1", 0), T._Gestionnaire)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    hote = f"127.0.0.1:{serveur.server_port}"

    def envoyer(chemin, corps, jeton=T.JETON):
        connexion = http.client.HTTPConnection("127.0.0.1", serveur.server_port, timeout=5)
        connexion.request("POST", chemin, json.dumps(corps), {"Host": hote, "Origin": f"http://{hote}",
                                                              "X-Nkap-Token": jeton, "Content-Type": "application/json"})
        reponse = connexion.getresponse()
        return reponse.status, json.loads(reponse.read())

    try:
        code, reponse = envoyer("/api/periode", {"periode": "M15"})
        assert code == 200 and reponse["periode"] == "M15" and C.PERIODE == "M15"
        assert envoyer("/api/periode", {"periode": "M1"})[0] == 400
        assert envoyer("/api/periode", {"periode": "H1"}, jeton="faux")[0] == 403
        code, reponse = envoyer("/api/bascule", {"bascule": {"actif": True, "heure": "18:00", "periode": "H1"}})
        assert code == 200 and reponse["bascule"]["heure"] == "18:00"
    finally:
        serveur.shutdown()
