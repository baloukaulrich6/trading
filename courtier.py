"""Connexion à un terminal MetaTrader 5 (Exness ou HFM) : données, positions et ordres."""
import logging
import os
from datetime import datetime, timedelta, timezone
from math import ceil, floor, isfinite
from time import sleep

import MetaTrader5 as mt5
import pandas as pd

import config as C
from rapport import montant_transaction

log = logging.getLogger("robot")

# Ratio risque/gain par défaut : la cible est à trois fois la distance du stop (1:3).
TP_MULTIPLE_R_DEFAUT = 3.0


def distance_stop_minimale(info) -> float:
    """Écart minimal accepté par le courtier entre le prix d'entrée et le stop.

    MT5 compare le stop au prix de sortie (bid pour un achat) : le spread s'ajoute au niveau
    minimal du symbole (trade_stops_level, ou trade_freeze_level s'il est plus grand),
    avec une marge de deux points.
    """
    point = getattr(info, "point", 0) or 0
    niveau = max(getattr(info, "trade_stops_level", 0) or 0, getattr(info, "trade_freeze_level", 0) or 0)
    return (niveau + (getattr(info, "spread", 0) or 0) + 2) * point


def placer_stop(prix: float, distance: float, achat: bool, info) -> float:
    """Stop à au moins `distance` du prix, aligné sur le pas de cotation en s'éloignant du prix."""
    pas = getattr(info, "trade_tick_size", 0) or info.point
    distance = max(distance, distance_stop_minimale(info))
    if not all(isfinite(v) and v > 0 for v in (prix, distance, pas)):
        raise ValueError("Prix, distance du stop ou pas de cotation invalide.")
    brut = prix - distance if achat else prix + distance
    stop = round((floor(brut / pas + 1e-9) if achat else ceil(brut / pas - 1e-9)) * pas, info.digits)
    if stop <= 0:
        raise ValueError("Stop invalide après alignement.")
    return stop


def multiple_objectif() -> float:
    """Multiple de la distance du stop utilisé pour la cible (NKAP_TP_MULTIPLE_R, 3 par défaut)."""
    return float(os.getenv("NKAP_TP_MULTIPLE_R", "").strip() or TP_MULTIPLE_R_DEFAUT)


def objectif_position(prix: float, stop: float, achat: bool, info) -> float:
    """Place la cible à un multiple de la distance entre l'entrée et le stop (3R par défaut)."""
    multiple = multiple_objectif()
    distance = prix - stop if achat else stop - prix
    pas = getattr(info, "trade_tick_size", 0) or info.point
    if not all(isfinite(v) and v > 0 for v in (prix, stop, distance, multiple, pas)):
        raise ValueError("Entrée, stop ou objectif de position invalide.")
    cible = prix + distance * multiple if achat else prix - distance * multiple
    if not isfinite(cible):
        raise ValueError("Objectif de position invalide.")
    cible = round(round(cible / pas) * pas, info.digits)
    if cible <= 0 or (cible <= prix if achat else cible >= prix):
        raise ValueError("Objectif de position invalide après arrondi.")
    return cible


class Courtier:
    def __init__(self, conf: dict):
        self.nom = conf["nom"]
        self.login = conf["login"]
        self.mot_de_passe = conf["mot_de_passe"]
        self.serveur = conf["serveur"]
        self.chemin = conf["chemin"]
        self.demo_uniquement = conf.get("demo_uniquement", False)
        self.reel_uniquement = conf.get("reel_uniquement", False)
        self.reel_confirme = conf.get("reel_confirme", False)

    # ---------- connexion ----------
    def connecter(self) -> None:
        params = {"login": self.login, "password": self.mot_de_passe,
                  "server": self.serveur, "timeout": C.MT5_TIMEOUT_MS}
        if self.chemin:
            params["path"] = self.chemin
        if not mt5.initialize(**params):
            raise ConnectionError(f"{self.nom} : connexion impossible {mt5.last_error()}")
        if self.demo_uniquement or self.reel_uniquement:
            compte = self.infos_compte()
            if (compte is None or compte.login != self.login
                    or compte.server.casefold() != self.serveur.casefold()
                    or not self.type_compte_valide(compte)):
                self.deconnecter()
                raise ConnectionError("MT5 n'a pas confirmé le type et l'identité du compte configuré.")
        log.info("%s connecté (serveur %s)", self.nom, self.serveur)

    def deconnecter(self) -> None:
        mt5.shutdown()

    def est_compte_reel(self) -> bool:
        compte = self.infos_compte()
        return (compte is None or getattr(compte, "trade_mode", None)
                != mt5.ACCOUNT_TRADE_MODE_DEMO)

    def type_compte_valide(self, compte) -> bool:
        if self.demo_uniquement:
            return compte.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO
        if self.reel_uniquement:
            return compte.trade_mode == mt5.ACCOUNT_TRADE_MODE_REAL
        return True

    def reel_autorise(self) -> bool:
        return self.reel_confirme or os.getenv("COMPTE_REEL_CONFIRME", "").strip().lower() == "oui"

    def verifier_envoi(self) -> None:
        compte = self.infos_compte()
        if (compte is None or not self.login or compte.login != self.login
                or not self.serveur or compte.server.casefold() != self.serveur.casefold()):
            raise RuntimeError("Compte MT5 actif différent du compte configuré.")
        if C.MODE != "ORDRES":
            raise RuntimeError("MODE=ORDRES est requis pour envoyer un ordre.")
        if not self.type_compte_valide(compte):
            raise RuntimeError("Le compte MT5 ne correspond plus au mode sélectionné.")
        if compte.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO and not self.reel_autorise():
            raise RuntimeError("La confirmation du compte réel est requise.")

    def positions_symbole(self, symbole: str) -> list:
        positions = mt5.positions_get(symbol=symbole)
        if positions is None:
            raise RuntimeError(f"Positions MT5 indisponibles pour {symbole} : {mt5.last_error()}")
        return list(positions)

    # ---------- informations ----------
    def bilan_jour(self, debut: datetime) -> tuple[float | None, int]:
        """Résultat du robot depuis `debut` (clôturé + latent) et nombre de trades fermés."""
        transactions = mt5.history_deals_get(debut, datetime.now(timezone.utc) + timedelta(seconds=1))
        if transactions is None:
            return None, 0
        robot = [d for d in transactions if d.magic == C.MAGIC]
        fermes = sum(1 for d in robot if getattr(d, "entry", -1) in (1, 2, 3))
        realise = sum(montant_transaction(d) for d in robot)
        return realise + sum(p.profit + p.swap for p in self.positions()), fermes

    def resultat_jour(self, debut: datetime) -> float | None:
        """Résultat du robot depuis `debut` : transactions clôturées + latent des positions ouvertes."""
        return self.bilan_jour(debut)[0]

    def plafonner_cible(self, symbole: str, achat: bool, volume: float, prix: float, cible: float,
                        info, devise: str) -> float:
        """Rapproche l'objectif pour que le gain visé ne dépasse pas NKAP_GAIN_MAX_USD."""
        facteur = {"USD": 1, "USC": 100}.get((devise or "").upper())
        if C.GAIN_MAX_USD <= 0 or facteur is None:
            return cible
        type_ordre = mt5.ORDER_TYPE_BUY if achat else mt5.ORDER_TYPE_SELL
        gain = mt5.order_calc_profit(type_ordre, symbole, volume, prix, cible)
        plafond = C.GAIN_MAX_USD * facteur
        if gain is None or not isfinite(gain) or gain <= plafond:
            return cible
        pas = getattr(info, "trade_tick_size", 0) or info.point
        distance = max(abs(cible - prix) * plafond / gain, distance_stop_minimale(info))
        brut = prix + distance if achat else prix - distance
        reduite = round((floor(brut / pas + 1e-9) if achat else ceil(brut / pas - 1e-9)) * pas, info.digits)
        return reduite if (reduite > prix if achat else 0 < reduite < prix) else cible

    def dossier_commun(self) -> str | None:
        """Dossier commun du terminal MT5, où l'expert CalendrierNkap écrit le calendrier."""
        return getattr(mt5.terminal_info(), "commondata_path", None)

    def infos_compte(self):
        return mt5.account_info()

    def info_symbole(self, symbole: str):
        return mt5.symbol_info(symbole)

    def trouver_symbole(self, base: str):
        """Trouve le vrai nom du symbole chez le courtier (EURUSD, EURUSDm, EURUSDc...).

        Chez HFM, les CFD sur cryptomonnaies sont préfixés par « # » (#BTCUSD) : ce préfixe
        est essayé après le nom de base.
        """
        compte = self.infos_compte() if self.nom == "HFM" else None
        racines = [base] if base.startswith("#") else [base, "#" + base]
        if compte is not None and compte.currency.upper() == "USC":
            nom = next((r + "c" for r in racines if mt5.symbol_info(r + "c") is not None), None)
        else:
            nom = next((r for r in racines if mt5.symbol_info(r) is not None), None)
            for racine in racines if nom is None else ():
                candidats = [s.name for s in (mt5.symbols_get(group=f"{racine}*") or [])
                             if s.name.startswith(racine)]
                if candidats:
                    nom = min(candidats, key=len)
                    break
        if nom is None:
            return None
        return nom if mt5.symbol_select(nom, True) else None

    def bougies(self, symbole: str, nombre: int = 400, essais: int = 3) -> pd.DataFrame:
        """Bougies CLÔTURÉES de la période configurée (la bougie en cours est exclue).

        Juste après l'installation, MT5 télécharge encore l'historique : la lecture est
        alors retentée quelques fois avant d'abandonner ce symbole pour ce passage.
        """
        periode = getattr(mt5, f"TIMEFRAME_{C.PERIODE}")
        for essai in range(essais):
            donnees = mt5.copy_rates_from_pos(symbole, periode, 1, nombre)
            if donnees is not None and len(donnees) > 0:
                break
            if essai + 1 < essais:
                mt5.symbol_select(symbole, True)
                sleep(1.0 + essai)
        else:
            raise ValueError(f"{self.nom} : historique {C.PERIODE} indisponible pour {symbole} {mt5.last_error()}")
        df = pd.DataFrame(donnees)
        df["time"] = pd.to_datetime(df["time"], unit="s")
        return df.set_index("time")[["open", "high", "low", "close", "tick_volume"]]

    def prix_actuel(self, symbole: str, sens: str) -> float:
        tick = mt5.symbol_info_tick(symbole)
        if tick is None:
            raise ValueError(f"Cotation MT5 indisponible pour {symbole}.")
        return tick.ask if sens == "achat" else tick.bid

    def cout_ordre(self, symbole: str, sens: str, volume: float, prix: float, stop: float):
        """Retourne le risque au stop et la marge, dans la devise du compte."""
        if not all(isfinite(v) and v > 0 for v in (volume, prix, stop)):
            raise ValueError("Prix, volume ou stop invalide.")
        type_ordre = mt5.ORDER_TYPE_BUY if sens == "achat" else mt5.ORDER_TYPE_SELL
        profit = mt5.order_calc_profit(type_ordre, symbole, volume, prix, stop)
        marge = mt5.order_calc_margin(type_ordre, symbole, volume, prix)
        if profit is None or marge is None or not isfinite(profit) or not isfinite(marge):
            raise ValueError(f"Calcul du risque ou de la marge indisponible pour {symbole}.")
        if profit >= 0 or marge < 0:
            raise ValueError(f"Stop ou marge incohérent pour {symbole}.")
        return -profit, marge

    def risque_ouvert(self) -> float:
        """Perte totale si tous les stops du robot sont touchés, dans la devise du compte.

        Un stop déjà au-delà du prix d'entrée compte pour zéro. Une position sans stop
        rend le risque inconnu, donc infini, ce qui bloque toute nouvelle entrée.
        """
        total = 0.0
        for p in self.positions():
            if not p.sl or p.sl <= 0:
                return float("inf")
            achat = p.type == mt5.POSITION_TYPE_BUY
            if (p.sl >= p.price_open) if achat else (p.sl <= p.price_open):
                continue
            type_ordre = mt5.ORDER_TYPE_BUY if achat else mt5.ORDER_TYPE_SELL
            resultat = mt5.order_calc_profit(type_ordre, p.symbol, p.volume, p.price_open, p.sl)
            if resultat is None or not isfinite(resultat):
                return float("inf")
            total += max(0.0, -resultat)
        return total

    def positions(self, symbole: str = None) -> list:
        brutes = self.positions_symbole(symbole) if symbole else mt5.positions_get()
        if brutes is None:
            raise RuntimeError(f"Positions MT5 indisponibles : {mt5.last_error()}")
        return [p for p in brutes if p.magic == C.MAGIC]

    # ---------- ordres ----------
    @staticmethod
    def _remplissage(info) -> int:
        """Mode de remplissage accepté par le symbole (évite l'erreur 'Unsupported filling mode')."""
        if info.filling_mode & 1:      # FOK autorisé
            return mt5.ORDER_FILLING_FOK
        if info.filling_mode & 2:      # IOC autorisé
            return mt5.ORDER_FILLING_IOC
        return mt5.ORDER_FILLING_RETURN

    def ouvrir(self, symbole: str, sens: str, volume: float, stop: float, module: str):
        self.verifier_envoi()
        if self.positions_symbole(symbole):
            return False, "une position existe déjà sur ce symbole"
        info = mt5.symbol_info(symbole)
        prix = self.prix_actuel(symbole, sens)
        achat = sens == "achat"
        compte = self.infos_compte()
        try:
            # Le prix a pu bouger depuis le calcul : le stop garde au moins l'écart minimal.
            stop = placer_stop(prix, prix - float(stop) if achat else float(stop) - prix, achat, info)
            risque, marge = self.cout_ordre(symbole, sens, volume, prix, stop)
            cible = objectif_position(prix, stop, sens == "achat", info)
            cible = self.plafonner_cible(symbole, achat, volume, prix, cible, info, compte.currency)
        except ValueError as erreur:
            return False, str(erreur)
        if risque > compte.equity * C.RISQUE_PAR_TRADE:
            return False, f"perte au stop recalculée trop élevée ({risque:.2f} {compte.currency})"
        if self.risque_ouvert() + risque > compte.equity * C.RISQUE_TOTAL:
            return False, f"risque total engagé au-delà de {C.RISQUE_TOTAL:.1%} du capital"
        if marge > compte.margin_free:
            return False, f"marge insuffisante ({marge:.2f} {compte.currency} requise)"
        demande = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbole,
            "volume": volume,
            "type": mt5.ORDER_TYPE_BUY if sens == "achat" else mt5.ORDER_TYPE_SELL,
            "price": prix,
            "sl": stop,
            "tp": cible,
            "deviation": 20,
            "magic": C.MAGIC,
            "comment": module,
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": self._remplissage(info),
        }
        controle = mt5.order_check(demande)
        if controle is None:
            return False, f"contrôle MT5 indisponible ({mt5.last_error()})"
        if controle.retcode != 0:
            return False, (f"contrôle MT5 refusé ({controle.retcode} : {controle.comment}) · prix {prix} · "
                           f"stop {stop} · TP {cible} · écart minimal {distance_stop_minimale(info):.{info.digits}f}")
        self.verifier_envoi()
        resultat = mt5.order_send(demande)
        if resultat is None:
            return False, f"order_send a échoué {mt5.last_error()}"
        if resultat.retcode == mt5.TRADE_RETCODE_DONE_PARTIAL:
            return True, f"ordre {resultat.order} partiellement exécuté · TP demandé {cible}"
        if resultat.retcode != mt5.TRADE_RETCODE_DONE:
            return False, (f"refusé (code {resultat.retcode} : {resultat.comment}) · prix {prix} · stop {stop} · "
                           f"TP {cible}")
        return True, f"ordre {resultat.order} exécuté à {resultat.price} · TP demandé {cible}"

    def proteger_objectif(self, position):
        self.verifier_envoi()
        position = next((p for p in self.positions(position.symbol)
                         if p.ticket == position.ticket), None)
        if position is None or position.tp > 0:
            return None
        achat = position.type == mt5.POSITION_TYPE_BUY
        info = self.info_symbole(position.symbol)
        if info is None:
            return False, "caractéristiques du symbole indisponibles"
        try:
            cible = objectif_position(position.price_open, position.sl, achat, info)
            compte = self.infos_compte()
            cible = self.plafonner_cible(position.symbol, achat, position.volume, position.price_open, cible,
                                         info, getattr(compte, "currency", ""))
            prix_sortie = self.prix_actuel(position.symbol, "vente" if achat else "achat")
        except ValueError as erreur:
            return False, str(erreur)
        if not isfinite(prix_sortie) or prix_sortie <= 0:
            return False, "cotation de sortie indisponible"
        atteint = prix_sortie >= cible if achat else prix_sortie <= cible
        if atteint:
            ok, detail = self.fermer(position)
            return ok, f"Objectif {cible} atteint · {detail}"
        self.verifier_envoi()
        resultat = mt5.order_send({
            "action": mt5.TRADE_ACTION_SLTP,
            "symbol": position.symbol,
            "position": position.ticket,
            "sl": position.sl,
            "tp": cible,
        })
        if resultat is None or resultat.retcode != mt5.TRADE_RETCODE_DONE:
            code = resultat.retcode if resultat else mt5.last_error()
            return False, f"TP {cible} refusé par MT5 ({code})"
        return True, f"TP {cible} enregistré sur le ticket {position.ticket}"

    def fermer(self, position):
        self.verifier_envoi()
        position = next((p for p in self.positions(position.symbol)
                         if p.ticket == position.ticket), None)
        if position is None:
            return False, "ticket du robot introuvable"
        info = mt5.symbol_info(position.symbol)
        vente = position.type == mt5.POSITION_TYPE_BUY
        demande = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": position.symbol,
            "volume": position.volume,
            "type": mt5.ORDER_TYPE_SELL if vente else mt5.ORDER_TYPE_BUY,
            "position": position.ticket,
            "price": self.prix_actuel(position.symbol, "vente" if vente else "achat"),
            "deviation": 20,
            "magic": C.MAGIC,
            "comment": "sortie",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": self._remplissage(info),
        }
        resultat = mt5.order_send(demande)
        if resultat is None or resultat.retcode != mt5.TRADE_RETCODE_DONE:
            code = resultat.retcode if resultat else mt5.last_error()
            return False, f"fermeture refusée ({code})"
        return True, f"position {position.ticket} fermée à {resultat.price}"
