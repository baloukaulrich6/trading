"""Tests du robot SANS MetaTrader : un faux MT5 avec des prix inventés remplace le vrai.

Lancer : python tests_robot.py
Chaque test affiche OK ou s'arrête sur une erreur.
"""
import os
import sys
import tempfile
import types

import numpy as np
import pandas as pd

# ---------- Faux module MetaTrader5 (injecté avant d'importer le robot) ----------
faux = types.ModuleType("MetaTrader5")
faux.TIMEFRAME_D1, faux.TIMEFRAME_H4, faux.TIMEFRAME_H1 = 16408, 16388, 16385
faux.TIMEFRAME_M30, faux.TIMEFRAME_M15 = 30, 15
faux.ORDER_TYPE_BUY, faux.ORDER_TYPE_SELL = 0, 1
faux.POSITION_TYPE_BUY = 0
faux.ORDER_FILLING_FOK, faux.ORDER_FILLING_IOC, faux.ORDER_FILLING_RETURN = 0, 1, 2
faux.TRADE_ACTION_DEAL, faux.ORDER_TIME_GTC, faux.TRADE_RETCODE_DONE = 1, 0, 10009
faux.ENVOIS = []

_hasard = np.random.default_rng(7)


def _serie(n, depart, vol):
    rendements = _hasard.normal(0.0002, vol, n)
    cloture = depart * np.exp(np.cumsum(rendements))
    ouverture = np.r_[cloture[0], cloture[:-1]]
    haut = np.maximum(ouverture, cloture) * (1 + np.abs(_hasard.normal(0, vol / 2, n)))
    bas = np.minimum(ouverture, cloture) * (1 - np.abs(_hasard.normal(0, vol / 2, n)))
    tableau = np.zeros(n, dtype=[("time", "i8"), ("open", "f8"), ("high", "f8"), ("low", "f8"),
                                 ("close", "f8"), ("tick_volume", "i8")])
    tableau["time"] = np.arange(n) * 86400 + 946684800
    tableau["open"], tableau["high"], tableau["low"], tableau["close"] = ouverture, haut, bas, cloture
    return tableau


# nom : (prix de départ, volatilité, décimales, taille du tick, valeur du tick, point)
SYMBOLES_FAUX = {"EURUSDm": (1.1, 0.006, 5, 0.00001, 1.0, 0.00001),
                 "XAUUSDm": (1800, 0.01, 2, 0.001, 0.1, 0.001)}
DONNEES = {nom: _serie(4000, v[0], v[1]) for nom, v in SYMBOLES_FAUX.items()}
faux.CAPITAL = 10000.0

faux.ACCOUNT_TRADE_MODE_DEMO = 0
faux.ACCOUNT_TRADE_MODE_REAL = 2
faux.TRADE_RETCODE_DONE_PARTIAL = 10010
faux.terminal_info = lambda: None
faux.order_calc_profit = lambda *args: -1.0
faux.order_calc_margin = lambda *args: 1.0
faux.order_check = lambda demande: types.SimpleNamespace(retcode=0)
faux.COMPTE = {}


def _initialiser(**params):
    faux.COMPTE.update(params)
    return True


faux.initialize = _initialiser
faux.shutdown = lambda: None
faux.last_error = lambda: (0, "ok")
faux.account_info = lambda: types.SimpleNamespace(login=1, equity=faux.CAPITAL, currency="USC",
                                                  leverage=100, margin_free=faux.CAPITAL,
                                                  server=faux.COMPTE.get("server", ""),
                                                  trade_mode=2 if "Real" in faux.COMPTE.get("server", "") else 0)


def _info(nom):
    if nom not in SYMBOLES_FAUX:
        return None
    _, _, decimales, taille, valeur, point = SYMBOLES_FAUX[nom]
    return types.SimpleNamespace(name=nom, digits=decimales, trade_tick_size=taille,
                                 trade_tick_value=valeur, volume_min=0.01, volume_max=200,
                                 volume_step=0.01, filling_mode=2, spread=12, point=point)


faux.symbol_info = _info
faux.symbols_get = lambda group=None: [types.SimpleNamespace(name=n) for n in SYMBOLES_FAUX
                                       if n.startswith(group.rstrip("*"))]
faux.symbol_select = lambda nom, visible: True
faux.copy_rates_from_pos = lambda s, tf, debut, nb: DONNEES[s][max(0, len(DONNEES[s]) - debut - nb):
                                                                len(DONNEES[s]) - debut]
faux.symbol_info_tick = lambda s: types.SimpleNamespace(ask=DONNEES[s]["close"][-1] * 1.00005,
                                                         bid=DONNEES[s]["close"][-1])
faux.positions_get = lambda symbol=None: []
faux.history_deals_get = lambda debut, fin: []


def _envoyer(demande):
    faux.ENVOIS.append(demande)
    return types.SimpleNamespace(retcode=10009, order=1, price=demande["price"], comment="ok")


faux.order_send = _envoyer
sys.modules["MetaTrader5"] = faux

# Réglages de test (avant l'import de config)
os.chdir(tempfile.mkdtemp())
os.environ.update({"MODE": "TEST", "NKAP_PERIODE": "", "CLAUDE_ACTIF": "non", "EXNESS_ACTIF": "oui", "HFM_ACTIF": "non",
                   "EXNESS_LOGIN": "1", "EXNESS_SERVEUR": "Exness-MT5Trial9",
                   "COMPTE_REEL_CONFIRME": "non"})

import backtest as B  # noqa: E402
import config as C  # noqa: E402
import indicateurs as ind  # noqa: E402
import risque as R  # noqa: E402
import robot  # noqa: E402
import strategie as S  # noqa: E402
import veto_claude as V  # noqa: E402


def bougies(nom):
    df = pd.DataFrame(DONNEES[nom])
    df["time"] = pd.to_datetime(df["time"], unit="s")
    return df.set_index("time")


def test_indicateurs():
    e = ind.even_better_sinewave(bougies("EURUSDm")["close"]).dropna()
    assert e.between(-1.0001, 1.0001).all(), "EBSW hors de [-1, 1]"
    r = ind.rsi(bougies("EURUSDm")["close"], 2)
    assert r.between(0, 100).all(), "RSI hors de [0, 100]"
    print("OK indicateurs")


def test_taille_position():
    standard = types.SimpleNamespace(trade_tick_size=0.00001, trade_tick_value=1.0,
                                     volume_min=0.01, volume_max=200, volume_step=0.01)
    cent = types.SimpleNamespace(trade_tick_size=0.00001, trade_tick_value=0.01,
                                 volume_min=0.01, volume_max=200, volume_step=0.01)
    assert R.taille_position(100, 0.0100, standard)[0] == 0.0, "100 $ standard devrait refuser"
    assert R.taille_position(100, 0.0010, standard)[0] == 0.01
    assert R.taille_position(10000, 0.0100, cent)[0] == 15.0, "1,5 % de 10 000 USC"
    assert R.taille_position(10000, 0.0100, cent, budget=50)[0] == 5.0, "budget total restant"
    assert R.taille_position(10000, 0.0100, cent, budget=0)[0] == 0.0, "risque total épuisé"
    print("OK taille de position (standard refusé à 100 $, cent accepté, budget total)")


def test_risque_ouvert():
    from unittest.mock import patch

    courtier = robot.Courtier(C.COURTIERS[0])
    vente = types.SimpleNamespace(symbol="EURUSDm", magic=C.MAGIC, type=1, volume=0.04,
                                  price_open=0.66428, sl=0.67515)
    protegee = types.SimpleNamespace(symbol="EURUSDm", magic=C.MAGIC, type=0, volume=1,
                                     price_open=1.1, sl=1.2)
    calcul = lambda t, s, v, ouverture, stop: -abs(stop - ouverture) * v * 1000  # noqa: E731
    with patch.object(faux, "positions_get", return_value=[vente, protegee]), \
         patch.object(faux, "order_calc_profit", side_effect=calcul):
        assert abs(courtier.risque_ouvert() - 0.4348) < 1e-9, "stop au-delà de l'entrée = 0"
    sans_stop = types.SimpleNamespace(**{**vars(vente), "sl": 0})
    with patch.object(faux, "positions_get", return_value=[sans_stop]):
        assert courtier.risque_ouvert() == float("inf"), "position sans stop : risque inconnu"
    print("OK risque ouvert (4 % au plus pour l'ensemble des positions)")


def test_veto():
    assert V.lire_decision('{"decision": "autoriser", "raison": "rien"}')[0] is True
    assert V.lire_decision('texte {"decision": "bloquer", "raison": "BCE"}')[0] is False
    assert V.lire_decision("pas de json")[0] is False
    print("OK lecture du veto (bloque en cas de doute)")


def test_backtest():
    historiques = {nom: (bougies(nom)[["open", "high", "low", "close", "tick_volume"]],
                         12 * SYMBOLES_FAUX[nom][5]) for nom in SYMBOLES_FAUX}
    B.lancer(historiques)
    print("OK backtest (chiffres sans valeur : prix inventés)")


def test_securite_ordres():
    S_original = S.signal_entree
    S.signal_entree = lambda ligne: {"sens": "achat", "module": "TUR", "stop": 0,
                                     "raison": "signal forcé pour le test"}
    try:
        C.MODE = "TEST"
        faux.ENVOIS.clear()
        robot.traiter_courtier(C.COURTIERS[0])
        assert not faux.ENVOIS, "le mode TEST ne doit envoyer aucun ordre"

        C.MODE = "ORDRES"
        C.COURTIERS[0]["serveur"] = "Exness-MT5Real9"
        faux.ENVOIS.clear()
        robot.traiter_courtier(C.COURTIERS[0])
        assert not faux.ENVOIS, "compte réel sans confirmation : aucun ordre"

        C.COURTIERS[0]["serveur"] = "Exness-MT5Trial9"
        faux.ENVOIS.clear()
        robot.traiter_courtier(C.COURTIERS[0])
        assert faux.ENVOIS, "compte démo en mode ORDRES : les ordres doivent partir"
        for demande in faux.ENVOIS:
            assert demande["sl"] < demande["price"] < demande["tp"]
    finally:
        S.signal_entree = S_original
        C.MODE = "TEST"
    print("OK sécurité des ordres (TEST, compte réel bloqué, démo autorisée)")


def test_objectif_position_existante():
    from unittest.mock import patch

    courtier = robot.Courtier(C.COURTIERS[0])
    position = types.SimpleNamespace(symbol="EURUSDm", ticket=321, magic=C.MAGIC,
                                     type=1, price_open=1.30469, sl=1.31940, tp=0, volume=0.03)
    with patch.object(C, "MODE", "ORDRES"), patch.dict(os.environ, {"NKAP_TP_MULTIPLE_R": "1"}):
        courtier.connecter()
        with patch.object(faux, "positions_get", return_value=[position]), \
             patch.object(faux, "TRADE_ACTION_SLTP", 6, create=True), \
             patch.object(faux, "order_send", return_value=types.SimpleNamespace(retcode=10009)) as envoi, \
             patch.object(courtier, "prix_actuel", return_value=1.30522) as cotation:
            assert courtier.proteger_objectif(position)[0]
            demande = envoi.call_args.args[0]
            assert demande == {"action": 6, "symbol": "EURUSDm", "position": 321,
                               "sl": 1.31940, "tp": 1.28998}
            cotation.assert_called_once_with("EURUSDm", "achat")
            cotation.return_value = 1.28997
            with patch.object(courtier, "fermer", return_value=(True, "fermé")) as fermer:
                assert courtier.proteger_objectif(position)[0]
                fermer.assert_called_once_with(position)
            position.tp = 1.28
            assert courtier.proteger_objectif(position) is None
            assert envoi.call_count == 1


def test_objectif_par_defaut_trois_r():
    from unittest.mock import patch

    from courtier import objectif_position

    info = types.SimpleNamespace(trade_tick_size=0.00001, point=0.00001, digits=5)
    with patch.dict(os.environ, {"NKAP_TP_MULTIPLE_R": ""}):
        assert objectif_position(0.66428, 0.67515, False, info) == 0.63167
        assert objectif_position(1.10000, 1.09000, True, info) == 1.13
    print("OK objectif par défaut à 3R (ratio 1:3)")


def test_bougies_periode_et_nouvel_essai():
    from unittest.mock import patch

    courtier = robot.Courtier(C.COURTIERS[0])
    appels = []
    reponses = [None, DONNEES["EURUSDm"][-50:]]

    def lire(symbole, periode, debut, nombre):
        appels.append(periode)
        return reponses.pop(0)

    with patch.object(faux, "copy_rates_from_pos", side_effect=lire), patch("courtier.sleep") as attente:
        assert len(courtier.bougies("EURUSDm", 50)) == 50
    assert appels == [faux.TIMEFRAME_M30] * 2, "M30 par défaut, puis un nouvel essai"
    attente.assert_called_once()
    with patch.object(faux, "copy_rates_from_pos", return_value=None), patch("courtier.sleep"):
        try:
            courtier.bougies("EURUSDm", 50)
        except ValueError as erreur:
            assert "historique M30" in str(erreur)
        else:
            raise AssertionError("un historique absent doit lever une erreur")
    print("OK bougies M30 avec nouvel essai pendant le chargement de l'historique")


def test_symboles_crypto_prefixes():
    from unittest.mock import patch

    courtier = robot.Courtier({**C.COURTIERS[1], "login": 1, "serveur": "HFMarketsGlobal-Live20"})
    disponibles = {"#BTCUSD", "#ETHUSD", "EURUSD", "#BTCUSDc"}

    def info(nom):
        return types.SimpleNamespace(name=nom) if nom in disponibles else None

    compte = types.SimpleNamespace(currency="USD")
    with patch.object(faux, "symbol_info", side_effect=info), \
         patch.object(faux, "symbols_get", return_value=[]), \
         patch.object(courtier, "infos_compte", return_value=compte):
        assert courtier.trouver_symbole("BTCUSD") == "#BTCUSD"
        assert courtier.trouver_symbole("#ETHUSD") == "#ETHUSD"
        assert courtier.trouver_symbole("EURUSD") == "EURUSD", "le nom exact reste prioritaire"
        assert courtier.trouver_symbole("BCHUSD") is None
        compte.currency = "USC"
        assert courtier.trouver_symbole("BTCUSD") == "#BTCUSDc"
        assert courtier.trouver_symbole("ETHUSD") is None
    print("OK symboles crypto préfixés par # chez HFM")


def test_annonce_reporte_l_entree():
    from datetime import UTC, datetime

    from calendrier_eco import Annonce

    annonce = Annonce(datetime(2026, 12, 2, 13, 30, tzinfo=UTC), "USD", 3, "CPI")
    planificateur = types.SimpleNamespace(annonce_bloquante=lambda symbole: annonce,
                                          reserver=lambda *a: (_ for _ in ()).throw(AssertionError("réservé")))
    ligne = S.preparer(bougies("EURUSDm")).iloc[-1]
    S_original = S.signal_entree
    S.signal_entree = lambda ligne: {"sens": "achat", "module": "TUR", "stop": 0, "raison": "test"}
    faux.ENVOIS.clear()
    try:
        courtier = robot.Courtier(C.COURTIERS[0])
        courtier.connecter()
        assert not robot.chercher_entree(courtier, "EURUSDm", ligne, 10000, True, "", planificateur)
    finally:
        S.signal_entree = S_original
    assert not faux.ENVOIS, "aucun ordre autour d'une annonce forte"
    with open(C.FICHIER_JOURNAL, encoding="utf-8") as journal:
        assert ";annonce;" in journal.read().splitlines()[-1]
    # Lancement direct (python robot.py) : pas de planificateur, le calendrier MT5 s'applique aussi.
    from datetime import timedelta
    from unittest.mock import patch

    from calendrier_eco import FICHIER

    dossier = tempfile.mkdtemp()
    chemin = os.path.join(dossier, FICHIER)
    os.makedirs(os.path.dirname(chemin))
    instant = int((datetime.now(UTC) + timedelta(minutes=10)).timestamp())
    with open(chemin, "w", encoding="utf-8") as fichier:
        fichier.write(f"utc;devise;importance;evenement\n{instant};USD;3;CPI\n")
    robot._CALENDRIERS.clear()
    S.signal_entree = lambda ligne: {"sens": "achat", "module": "TUR", "stop": 0, "raison": "test"}
    faux.ENVOIS.clear()
    try:
        with patch.object(robot.Courtier, "dossier_commun", return_value=dossier):
            courtier = robot.Courtier(C.COURTIERS[0])
            courtier.connecter()
            assert not robot.chercher_entree(courtier, "EURUSDm", ligne, 10000, True, "", None)
    finally:
        S.signal_entree = S_original
        robot._CALENDRIERS.clear()
    assert not faux.ENVOIS, "robot.py seul : aucun ordre autour d'une annonce forte"
    print("OK signal reporté autour d'une annonce forte (tâche automatique et robot.py seul)")


def test_stop_respecte_l_ecart_minimal():
    from unittest.mock import patch

    from courtier import distance_stop_minimale, placer_stop

    crypto = types.SimpleNamespace(point=0.001, trade_tick_size=0.01, digits=3, spread=50,
                                   trade_stops_level=500, trade_freeze_level=0)
    assert abs(distance_stop_minimale(crypto) - 0.552) < 1e-9
    assert placer_stop(214.624, 0.30, True, crypto) == 214.07, "élargi à 0,552 puis aligné vers le bas"
    assert placer_stop(214.624, 0.30, False, crypto) == 215.18, "élargi puis aligné vers le haut"
    assert placer_stop(214.624, 1.234, True, crypto) == 213.39, "distance ATR conservée si suffisante"

    # Passage complet : le stop envoyé respecte l'écart minimal du symbole.
    info_origine = faux.symbol_info

    def info_large(nom):
        info = info_origine(nom)
        if info is not None:
            info.trade_stops_level = 5000
        return info

    S_original = S.signal_entree
    S.signal_entree = lambda ligne: {"sens": "achat", "module": "TUR", "stop": 0, "raison": "test"}
    faux.ENVOIS.clear()
    try:
        with patch.object(faux, "symbol_info", side_effect=info_large), patch.object(C, "MODE", "ORDRES"):
            courtier = robot.Courtier(C.COURTIERS[0])
            courtier.connecter()
            ligne = S.preparer(bougies("EURUSDm")).iloc[-1]
            robot.chercher_entree(courtier, "EURUSDm", ligne, 10000, True, "", None)
    finally:
        S.signal_entree = S_original
    assert faux.ENVOIS, "l'ordre doit partir avec un stop élargi"
    demande = faux.ENVOIS[-1]
    ecart = demande["price"] - demande["sl"]
    assert ecart >= (5000 + 12) * 0.00001, f"stop trop proche : {ecart}"
    # Un stop impossible (ATR supérieur au prix) refuse ce signal sans interrompre le passage.
    S.signal_entree = lambda ligne: {"sens": "achat", "module": "TUR", "stop": 0, "raison": "test"}
    faux.ENVOIS.clear()
    try:
        with patch.object(C, "MODE", "ORDRES"):
            courtier = robot.Courtier(C.COURTIERS[0])
            courtier.connecter()
            aberrante = ligne.copy()
            aberrante["atr"] = 10.0
            assert robot.chercher_entree(courtier, "EURUSDm", aberrante, 10000, True, "", None) is False
    finally:
        S.signal_entree = S_original
    assert not faux.ENVOIS
    with open(C.FICHIER_JOURNAL, encoding="utf-8") as journal:
        assert ";refus taille;" in journal.read().splitlines()[-1]
    print("OK stop au moins à l'écart minimal du courtier et aligné sur le pas de cotation")


def test_protections_du_robot():
    from unittest.mock import patch

    vente_eur = types.SimpleNamespace(symbol="EURUSDm", ticket=7, magic=C.MAGIC, type=1, volume=0.02,
                                      price_open=1.0834, sl=1.0846, tp=1.0798, profit=0.0, swap=0.0,
                                      comment="TUR")
    ligne = S.preparer(bougies("XAUUSDm")).iloc[-1]
    S_original = S.signal_entree
    S.signal_entree = lambda ligne: {"sens": "vente", "module": "TUR", "stop": 0, "raison": "test"}
    faux.ENVOIS.clear()
    try:
        with patch.object(faux, "positions_get", return_value=[vente_eur]), patch.object(C, "MODE", "ORDRES"):
            courtier = robot.Courtier(C.COURTIERS[0])
            courtier.connecter()
            assert robot.chercher_entree(courtier, "XAUUSDm", ligne, 10000, True, "", None) is False
    finally:
        S.signal_entree = S_original
    assert not faux.ENVOIS, "USD en hausse déjà engagé : pas de second pari identique"
    with open(C.FICHIER_JOURNAL, encoding="utf-8") as journal:
        assert ";exposition;" in journal.read().splitlines()[-1]

    # Une journée qui a perdu plus de 3 % bloque les nouvelles entrées du passage complet.
    perte = types.SimpleNamespace(magic=C.MAGIC, profit=-400.0, commission=0.0, swap=0.0, fee=0.0)
    S.signal_entree = lambda ligne: {"sens": "achat", "module": "TUR", "stop": 0, "raison": "test"}
    C.COURTIERS[0]["serveur"] = "Exness-MT5Trial9"
    if os.path.exists(C.FICHIER_ETAT):
        os.remove(C.FICHIER_ETAT)
    faux.ENVOIS.clear()
    try:
        with patch.object(C, "MODE", "ORDRES"):
            robot.traiter_courtier(C.COURTIERS[0])
        assert faux.ENVOIS, "témoin : sans perte du jour, l'ordre part"
        faux.ENVOIS.clear()
        with patch.object(faux, "history_deals_get", return_value=[perte]), patch.object(C, "MODE", "ORDRES"):
            robot.traiter_courtier(C.COURTIERS[0])
    finally:
        S.signal_entree = S_original
    assert not faux.ENVOIS, "perte du jour : aucune nouvelle entrée"
    with open(C.FICHIER_ETAT, encoding="utf-8") as fichier:
        assert "perte du jour" in fichier.read()

    # Une perte antérieure à la mise en place de la protection ne bloque pas.
    import json
    from datetime import UTC, datetime, timedelta

    os.remove(C.FICHIER_ETAT)
    periodes = []
    S.signal_entree = lambda ligne: {"sens": "achat", "module": "TUR", "stop": 0, "raison": "test"}
    faux.ENVOIS.clear()
    try:
        robot.R.debut_protection("EXNESS", datetime.now(UTC) + timedelta(minutes=5))

        def historique(debut, fin):
            periodes.append(debut)
            return [perte] if debut < datetime.now(UTC) else []

        with patch.object(faux, "history_deals_get", side_effect=historique), patch.object(C, "MODE", "ORDRES"):
            robot.traiter_courtier(C.COURTIERS[0])
    finally:
        S.signal_entree = S_original
    assert faux.ENVOIS, "la perte d'avant la protection ne bloque pas"
    assert periodes and periodes[0] > datetime.now(UTC), "résultat compté depuis la mise en place"
    with open(C.FICHIER_ETAT, encoding="utf-8") as fichier:
        assert json.load(fichier)["EXNESS"]["jour"]["verrou"] is None
    print("OK une position par devise et par sens, et protection de la journée")


def test_gain_vise_plafonne():
    from unittest.mock import patch

    courtier = robot.Courtier(C.COURTIERS[0])
    info = types.SimpleNamespace(point=0.00001, trade_tick_size=0.00001, digits=5, spread=12,
                                 trade_stops_level=0, trade_freeze_level=0)
    gain = lambda t, s, v, ouverture, fin: abs(fin - ouverture) * v * 100000  # noqa: E731
    with patch.object(faux, "order_calc_profit", side_effect=gain), patch.object(C, "GAIN_MAX_USD", 5.0):
        # 0,10 lot, TP à 100 pips = 100 $ visés : ramené à 5 pips = 5 $.
        assert courtier.plafonner_cible("EURUSDm", True, 0.1, 1.1, 1.11, info, "USD") == 1.1005
        assert courtier.plafonner_cible("EURUSDm", False, 0.1, 1.1, 1.09, info, "USD") == 1.0995
        assert courtier.plafonner_cible("EURUSDm", True, 0.01, 1.1, 1.103, info, "USD") == 1.103, "3 $ : inchangé"
        # Compte Cent : 5 $ = 500 USC.
        assert courtier.plafonner_cible("EURUSDm", True, 0.1, 1.1, 1.11, info, "USC") == 1.11
    with patch.object(faux, "order_calc_profit", side_effect=gain), patch.object(C, "GAIN_MAX_USD", 0):
        assert courtier.plafonner_cible("EURUSDm", True, 0.1, 1.1, 1.11, info, "USD") == 1.11, "0 désactive"
    print("OK gain visé plafonné à NKAP_GAIN_MAX_USD par trade")


if __name__ == "__main__":
    test_indicateurs()
    test_taille_position()
    test_risque_ouvert()
    test_veto()
    test_backtest()
    test_securite_ordres()
    test_objectif_position_existante()
    test_objectif_par_defaut_trois_r()
    test_bougies_periode_et_nouvel_essai()
    test_symboles_crypto_prefixes()
    test_annonce_reporte_l_entree()
    test_stop_respecte_l_ecart_minimal()
    test_protections_du_robot()
    test_gain_vise_plafonne()
    print("\nTous les tests sont passés.")
