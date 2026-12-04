import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import config as C
import risque as R


def _position(symbole, achat):
    return SimpleNamespace(symbol=symbole, type=0 if achat else 1)


def test_paris_de_chaque_position():
    assert R.expositions("EURUSDc", False) == {("EUR", "baisse"), ("USD", "hausse")}
    assert R.expositions("#BTCUSD", True) == {("BTC", "hausse"), ("USD", "baisse")}
    assert R.expositions("XAUUSD", True) == {("XAU", "hausse"), ("USD", "baisse")}
    assert R.expositions("USOIL", True) == {("USOIL", "hausse")}


def test_scenario_du_2_decembre():
    """Vente EURUSD ouverte : vente GBPUSD et achat USDCHF répètent « USD en hausse »."""
    ouvertes = [_position("EURUSD", False)]
    assert "USD en hausse" in R.conflit_exposition(ouvertes, "GBPUSD", False, 1)
    assert "USD en hausse" in R.conflit_exposition(ouvertes, "USDCHF", True, 1)
    assert "EUR en baisse" in R.conflit_exposition(ouvertes, "EURJPY", False, 1)
    assert R.conflit_exposition(ouvertes, "USDJPY", False, 1) is None, "pari opposé sur le dollar"
    assert R.conflit_exposition(ouvertes, "XAUUSD", True, 1) is None
    assert R.conflit_exposition(ouvertes, "GBPUSD", False, 2) is None, "réglable"


@pytest.fixture
def etat(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(C, "PERTE_JOUR", 0.03)
    monkeypatch.setattr(C, "GAINS_RENDUS", 0.5)
    monkeypatch.setattr(C, "GAIN_MIN_PROTEGE", 0.02)
    monkeypatch.setattr(C, "TRADES_MIN_JOUR", 5)
    (tmp_path / C.FICHIER_ETAT).write_text(json.dumps({"HFM": {"capital_depart": 19.6}}))
    return tmp_path / C.FICHIER_ETAT


def test_gains_du_jour_proteges(etat):
    assert R.protection_jour("HFM", "2026-12-02", 13.0, 33.0, trades=5) == (False, "ok")
    assert R.protection_jour("HFM", "2026-12-02", 7.0, 27.0, trades=5) == (False, "ok"), "moins de la moitié rendue"
    assert R.protection_jour("HFM", "2026-12-02", 6.4, 26.4, trades=4) == (False, "ok"), "moins de 5 trades"
    bloque, motif = R.protection_jour("HFM", "2026-12-02", 6.4, 26.4, trades=5)
    assert bloque and "+13.00" in motif
    assert R.protection_jour("HFM", "2026-12-02", 12.0, 32.0, trades=6)[0], "verrou jusqu'au lendemain"
    assert R.protection_jour("HFM", "2026-12-03", 0.0, 26.4) == (False, "ok"), "nouveau jour"
    assert json.loads(etat.read_text())["HFM"]["capital_depart"] == 19.6, "arrêt d'urgence conservé"


def test_scenario_du_4_decembre(etat):
    """+2,38 puis 0 après un seul trade : la journée continue."""
    assert R.protection_jour("HFM", "2026-12-04", 2.38, 27.0, trades=1) == (False, "ok")
    assert R.protection_jour("HFM", "2026-12-04", 0.0, 24.62, trades=1) == (False, "ok")
    assert R.protection_jour("HFM", "2026-12-04", -0.8, 23.8, trades=1)[0], "la perte du jour agit dès le 1er trade"


def test_perte_du_jour_et_donnee_absente(etat):
    assert R.protection_jour("HFM", "2026-12-02", -0.5, 24.5) == (False, "ok")
    bloque, motif = R.protection_jour("HFM", "2026-12-02", -0.8, 24.2)
    assert bloque and "perte du jour" in motif
    assert R.protection_jour("HFM", "2026-12-04", None, 25.0)[0], "résultat inconnu : prudence"


def test_petit_gain_non_verrouille(etat):
    assert R.protection_jour("HFM", "2026-12-02", 0.2, 25.2) == (False, "ok")
    assert R.protection_jour("HFM", "2026-12-02", 0.0, 25.0) == (False, "ok"), "sous 2 % : pas de verrou"


def test_trades_clotures_regroupes_par_position():
    import rapport

    def deal(ticket, position, entry, type_, price, profit, magic=20261121, symbole="EURUSD", time=0):
        return SimpleNamespace(ticket=ticket, position_id=position, entry=entry, type=type_, price=price,
                               profit=profit, commission=-0.1 if entry == 0 else 0.0, swap=0.0, fee=0.0,
                               magic=magic, symbol=symbole, volume=0.02, time=time)

    deals = [deal(1, 10, 0, 1, 1.0834, 0.0, time=100), deal(2, 10, 1, 0, 1.08459, -2.38, time=200),
             deal(3, 11, 0, 0, 161.058, 0.0, symbole="USDJPY", time=150),
             deal(4, 11, 1, 1, 161.416, 4.44, symbole="USDJPY", time=300),
             deal(5, 12, 0, 0, 1.3, 0.0, time=400),
             deal(6, 13, 0, 0, 1.1, 0.0, magic=1, time=50), deal(7, 13, 1, 1, 1.2, 9.0, magic=1, time=60)]
    trades = rapport.trades_clotures(deals, 20261121)
    assert [(t["symbole"], t["sens"], t["prix_entree"], t["prix_sortie"]) for t in trades] == [
        ("EURUSD", "vente", 1.0834, 1.08459), ("USDJPY", "achat", 161.058, 161.416)]
    assert trades[0]["net"] == pytest.approx(-2.48), "commission incluse"
    assert rapport.trades_clotures(None, 20261121) == []


def test_pertes_anterieures_a_la_protection_ignorees(etat):
    from datetime import UTC, datetime

    contenu = json.loads(etat.read_text())
    contenu["HFM"]["jour"] = {"date": "2026-12-03", "pic": 0.0, "verrou": "perte du jour -2.38"}
    etat.write_text(json.dumps(contenu))
    mise_a_jour = datetime(2026, 12, 3, 9, 15, tzinfo=UTC)
    assert R.debut_protection("HFM", mise_a_jour) == mise_a_jour
    assert "jour" not in json.loads(etat.read_text())["HFM"], "ancien blocage levé"
    assert R.protection_jour("HFM", "2026-12-03", 0.0, 24.69) == (False, "ok")
    assert R.debut_protection("HFM", datetime(2026, 12, 4, tzinfo=UTC)) == mise_a_jour, "date conservée"
    assert json.loads(etat.read_text())["HFM"]["capital_depart"] == 19.6
