import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from calendrier_eco import FICHIER, Calendrier, devises_du_symbole

MAINTENANT = datetime(2026, 12, 2, 13, 0, tzinfo=UTC)


def test_devises_des_symboles():
    assert devises_du_symbole("EURUSDc") == {"EUR", "USD"}
    assert devises_du_symbole("#BTCUSD") == {"BTC", "USD"}
    assert devises_du_symbole("XAUUSD") == {"USD"}
    assert devises_du_symbole("USOIL") == {"USD"}
    assert devises_du_symbole("NAS100") == set()


def _ecrire(dossier, lignes, age=timedelta(0)):
    chemin = dossier / FICHIER
    chemin.parent.mkdir(parents=True)
    chemin.write_text("utc;devise;importance;evenement\n" + "".join(
        f"{int(instant.timestamp())};{devise};{importance};{titre}\n" for instant, devise, importance, titre in lignes
    ), encoding="utf-8")
    horodatage = (datetime.now(UTC) - age).timestamp()
    os.utime(chemin, (horodatage, horodatage))


def test_annonce_bloquante_et_etat(tmp_path):
    _ecrire(tmp_path, [
        (MAINTENANT + timedelta(minutes=20), "USD", 3, "Nonfarm Payrolls"),
        (MAINTENANT + timedelta(minutes=10), "EUR", 2, "Discours BCE"),
        (MAINTENANT + timedelta(hours=5), "JPY", 3, "BoJ"),
    ])
    with open(tmp_path / FICHIER, "a", encoding="utf-8") as f:
        f.write("pas;une;ligne\n")
    calendrier = Calendrier(lambda: str(tmp_path), 30)
    annonce = calendrier.annonce_bloquante("EURUSDc", MAINTENANT)
    assert annonce is not None and annonce.devise == "USD" and calendrier.etat == "ok"
    assert calendrier.annonce_bloquante("EURGBP", MAINTENANT) is None, "importance moyenne ignorée"
    assert calendrier.annonce_bloquante("USDJPY", MAINTENANT + timedelta(hours=1)) is None, "fenêtre dépassée"
    assert calendrier.annonce_bloquante("USDJPY", MAINTENANT + timedelta(hours=4, minutes=45)).titre == "BoJ"
    assert [a["devise"] for a in calendrier.prochaines(MAINTENANT)] == ["USD", "JPY"]
    assert Calendrier(lambda: str(tmp_path), 0).annonce_bloquante("EURUSD", MAINTENANT) is None, "filtre désactivé"


def test_calendrier_absent_ou_ancien(tmp_path):
    absent = Calendrier(lambda: str(tmp_path), 30)
    assert absent.annonce_bloquante("EURUSD", MAINTENANT) is None and absent.etat == "absent"
    assert Calendrier(lambda: None, 30).prochaines(MAINTENANT) == []
    _ecrire(tmp_path, [(MAINTENANT, "USD", 3, "CPI")], age=timedelta(hours=3))
    ancien = Calendrier(lambda: str(tmp_path), 30)
    assert ancien.annonce_bloquante("EURUSD", MAINTENANT) is not None and ancien.etat == "ancien"


def test_dossier_conserve_pendant_une_deconnexion(tmp_path):
    _ecrire(tmp_path, [(MAINTENANT + timedelta(minutes=5), "USD", 3, "CPI")])
    connecte = [str(tmp_path)]
    horloge = [0.0]
    calendrier = Calendrier(lambda: connecte[0], 30, horloge=lambda: horloge[0])
    assert calendrier.annonce_bloquante("EURUSD", MAINTENANT) is not None
    connecte[0], horloge[0] = None, 60.0
    assert calendrier.prochaines(MAINTENANT), "publication hors connexion : annonces conservées"
    connecte[0], horloge[0] = str(tmp_path), 75.0
    assert calendrier.annonce_bloquante("EURUSD", MAINTENANT) is not None and calendrier.etat == "ok"


def test_accents_de_l_expert(tmp_path):
    from calendrier_eco import decoder, lire

    texte = "utc;devise;importance;evenement\n1796000000;EUR;3;Discours de la présidente de la BCE\n"
    for encodage in ("cp1252", "utf-8", "utf-16"):
        chemin = tmp_path / f"{encodage}.csv"
        chemin.write_bytes(texte.encode(encodage))
        assert lire(chemin)[0].titre == "Discours de la présidente de la BCE", encodage
    assert decoder("Offres d’emploi".encode("cp1252")) == "Offres d’emploi"
