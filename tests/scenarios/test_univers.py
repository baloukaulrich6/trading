import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from univers_marches import marches


def test_univers_hfm_par_defaut_couvre_metaux_energie_et_crypto(monkeypatch):
    monkeypatch.delenv("HFM_MARCHES", raising=False)
    univers = marches("HFM")
    for symbole in ("EURUSD", "AUDUSD", "XAUUSD", "XAGUSD", "USOIL", "UKOIL", "BTCUSD", "ETHUSD"):
        assert symbole in univers
    assert len(univers) == len(set(univers))


def test_univers_hfm_personnalise(monkeypatch):
    monkeypatch.setenv("HFM_MARCHES", " eurusd, XAUUSD,eurusd ,")
    assert marches("HFM") == ("EURUSD", "XAUUSD")

