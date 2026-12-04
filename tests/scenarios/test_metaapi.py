import asyncio
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE))

from faux_metaapi import MAINTENANT, FaussePasserelle

import metaapi_mt5 as M


@pytest.fixture
def module():
    passerelle = FaussePasserelle()
    return M.ModuleMetaApi(passerelle, horloge=lambda: MAINTENANT), passerelle


def test_compte_et_identite(module):
    mt5, passerelle = module
    assert mt5.initialize(login=12345, server="hfmarketssv-demo2")
    compte = mt5.account_info()
    assert (compte.currency, compte.margin_free, compte.trade_mode) == ("USC", 2000.0, mt5.ACCOUNT_TRADE_MODE_DEMO)
    assert not mt5.initialize(login=999, server="HFMarketsSV-Demo2")
    passerelle.infos["type"] = "INCONNU"
    assert mt5.account_info().trade_mode == mt5.ACCOUNT_TRADE_MODE_REAL, "type inconnu = réel"


def test_symboles_et_valeur_du_tick(module):
    mt5, _ = module
    info = mt5.symbol_info("EURUSDc")
    assert (info.digits, info.trade_tick_size, info.trade_tick_value, info.volume_min) == (5, 0.00001, 1.0, 0.01)
    assert info.filling_mode == 2 and info.spread == 10
    assert mt5.symbol_info("GBPUSDc") is None
    assert [s.name for s in mt5.symbols_get(group="EURUSD*")] == ["EURUSDc"]
    perte = mt5.order_calc_profit(mt5.ORDER_TYPE_SELL, "EURUSDc", 0.04, 0.66428, 0.67515)
    assert perte == pytest.approx(-43.48), "1 USC par tick et par lot"


def test_bougies_d1_cloturees_seulement(module):
    mt5, passerelle = module
    cloturees = mt5.copy_rates_from_pos("EURUSDc", mt5.TIMEFRAME_D1, 1, 400)
    assert len(cloturees) == 400
    derniere = datetime.fromtimestamp(int(cloturees["time"][-1]), UTC)
    assert derniere == datetime(2026, 11, 28, 22, 0, tzinfo=UTC), "la bougie ouverte le 29 à 22 h est en cours"
    en_cours = mt5.copy_rates_from_pos("EURUSDc", mt5.TIMEFRAME_D1, 0, 1)
    assert datetime.fromtimestamp(int(en_cours["time"][-1]), UTC).day == 29
    appels = passerelle.appels_bougies
    mt5.copy_rates_from_pos("EURUSDc", mt5.TIMEFRAME_D1, 1, 1)
    assert passerelle.appels_bougies == appels, "cache des bougies"
    assert len(mt5.copy_rates_from_pos("EURUSDc", mt5.TIMEFRAME_H1, 1, 10)) == 10
    assert mt5.copy_rates_from_pos("EURUSDc", 16390, 1, 10) is None, "H6 non pris en charge"


def test_ordres_et_refus(module):
    mt5, passerelle = module
    demande = {"action": mt5.TRADE_ACTION_DEAL, "symbol": "EURUSDc", "volume": 0.02, "type": mt5.ORDER_TYPE_BUY,
               "price": 1.0901, "sl": 1.08, "tp": 1.12, "magic": 20261121, "comment": "TUR", "deviation": 20}
    assert mt5.order_check({**demande, "sl": 0}).retcode == mt5.TRADE_RETCODE_INVALID_STOPS
    assert mt5.order_check({**demande, "volume": 0.015}).retcode == mt5.TRADE_RETCODE_INVALID_VOLUME
    assert mt5.order_check(demande).retcode == 0
    assert mt5.order_send({**demande, "sl": 0}).retcode == mt5.TRADE_RETCODE_INVALID_STOPS
    assert not passerelle.ordres, "aucun ordre sans stop"

    resultat = mt5.order_send(demande)
    assert resultat.retcode == mt5.TRADE_RETCODE_DONE and resultat.price == pytest.approx(1.0901)
    assert passerelle.ordres[-1] == ("ouvrir", "achat", "EURUSDc", 0.02, 1.08, 1.12,
                                     {"comment": "TUR", "magic": 20261121, "slippage": 20})
    position = mt5.positions_get(symbol="EURUSDc")[0]
    assert (position.ticket, position.type, position.magic, position.sl, position.tp) == (501, 0, 20261121, 1.08, 1.12)

    assert mt5.order_send({"action": mt5.TRADE_ACTION_SLTP, "symbol": "EURUSDc", "position": 501,
                           "sl": 1.08, "tp": 1.15}).retcode == mt5.TRADE_RETCODE_DONE
    assert passerelle.ordres[-1] == ("modifier", "501", 1.08, 1.15)
    assert mt5.order_send({**demande, "position": 501, "type": mt5.ORDER_TYPE_SELL}).retcode == 10009
    assert passerelle.ordres[-1][:2] == ("fermer", "501")

    passerelle.refus = M.ErreurOrdre("Not enough money", 10019, "TRADE_RETCODE_NO_MONEY")
    assert mt5.order_send(demande).retcode == 10019
    passerelle.refus = TimeoutError("délai dépassé")
    assert mt5.order_send(demande) is None, "issue inconnue : pas de succès supposé"
    assert "délai" in mt5.last_error()[1]


def test_historique(module):
    mt5, _ = module
    transaction = mt5.history_deals_get(MAINTENANT, MAINTENANT)[0]
    assert (transaction.ticket, transaction.entry, transaction.magic) == (77, mt5.DEAL_ENTRY_OUT, 20261121)
    assert transaction.time_msc == int(MAINTENANT.timestamp() * 1000)
    assert transaction.profit + transaction.commission + transaction.swap + transaction.fee == pytest.approx(11.9)


class _ConnexionSdk:
    def __init__(self):
        self.pages = [{"deals": [{"id": str(i)} for i in range(1000)]}, {"deals": [{"id": "x"}]}]

    async def connect(self):
        pass

    async def wait_synchronized(self):
        pass

    async def close(self):
        pass

    async def get_account_information(self):
        return {"login": 1, "currency": "USC"}

    async def get_deals_by_time_range(self, debut, fin, decalage, limite):
        return self.pages.pop(0)

    async def create_market_buy_order(self, symbole, volume, stop, cible, options):
        erreur = Exception("Not enough money")
        erreur.numericCode, erreur.stringCode = 10019, "TRADE_RETCODE_NO_MONEY"
        raise erreur


class _CompteSdk:
    def __init__(self, etat):
        self.state = etat

    async def wait_connected(self):
        pass

    def get_rpc_connection(self):
        return _ConnexionSdk()


def _fabrique(etat):
    async def compte(identifiant):
        await asyncio.sleep(0)
        return _CompteSdk(etat)

    return lambda jeton: SimpleNamespace(metatrader_account_api=SimpleNamespace(get_account=compte),
                                         close=lambda: None)


def test_passerelle_reelle_avec_faux_sdk():
    passerelle = M.PasserelleMetaApi("jeton", "compte", delai=5, fabrique=_fabrique("DEPLOYED"))
    assert passerelle.compte()["currency"] == "USC"
    assert len(passerelle.transactions(MAINTENANT, MAINTENANT)) == 1001, "pagination"
    with pytest.raises(M.ErreurOrdre) as refus:
        passerelle.ouvrir("achat", "EURUSDc", 0.01, 1.0, None, {})
    assert refus.value.code == 10019
    passerelle.fermer_session()
    with pytest.raises(ConnectionError, match="déploie"):
        M.PasserelleMetaApi("jeton", "compte", delai=5, fabrique=_fabrique("UNDEPLOYED")).compte()


SCRIPT = """
import json, sys
sys.path[:0] = [sys.argv[1], sys.argv[2]]
import metaapi_mt5, faux_metaapi
passerelle = faux_metaapi.FaussePasserelle(sys.argv[3])
metaapi_mt5.installer(passerelle, horloge=lambda: faux_metaapi.MAINTENANT)
import config as C, robot, strategie as S
S.signal_entree = lambda ligne: {"sens": "achat", "module": "TUR", "stop": 0, "raison": "test"}
robot.configurer_log()
robot.traiter_courtier(next(c for c in C.COURTIERS if c["nom"] == "HFM"))
assert set(passerelle.periodes) == {"30m"}, passerelle.periodes
print(json.dumps([list(o[:6]) + [o[6]] for o in passerelle.ordres]))
"""


def _passage(tmp_path, type_compte):
    env = {**os.environ, "MODE": "ORDRES", "HFM_ACTIF": "oui", "EXNESS_ACTIF": "non", "HFM_LOGIN": "12345",
           "HFM_SERVEUR": "HFMarketsSV-Demo2", "HFM_MARCHES": "EURUSD,XAUUSD,USOIL", "CLAUDE_ACTIF": "non",
           "COMPTE_REEL_CONFIRME": "non", "NKAP_TP_MULTIPLE_R": "", "NKAP_PERIODE": ""}
    sortie = subprocess.run([sys.executable, "-c", SCRIPT, str(RACINE), str(Path(__file__).parent), type_compte],
                            cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120, check=True)
    return json.loads(sortie.stdout.strip().splitlines()[-1])


def test_passage_complet_du_robot_via_metaapi(tmp_path):
    ordres = _passage(tmp_path, "ACCOUNT_TRADE_MODE_DEMO")
    assert ordres, "compte démo en mode ORDRES : un ordre doit partir"
    for _, sens, symbole, volume, stop, cible, options in ordres:
        prix = FaussePasserelle().prix(symbole)["ask"]
        assert sens == "achat" and stop < prix < cible
        assert cible - prix == pytest.approx(3 * (prix - stop), abs=0.0002 * prix), "ratio 1:3"
        perte = (prix - stop) / FaussePasserelle().specification(symbole)["tickSize"] * volume
        assert perte <= 2000 * 0.015 + 1e-6, "1,5 % au plus par position"
        assert options["magic"] == 20261121
    reel = tmp_path / "reel"
    reel.mkdir()
    assert _passage(reel, "ACCOUNT_TRADE_MODE_REAL") == [], "compte réel sans confirmation : aucun ordre"
