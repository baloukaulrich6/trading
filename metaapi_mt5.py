"""Remplaçant du module MetaTrader5 qui passe par l'API cloud MetaApi.

Le robot n'a alors besoin d'aucun terminal MetaTrader 5 local : MetaApi maintient la
connexion au compte HFM sur ses serveurs. Seules les fonctions MT5 utilisées par Nkap
sont reproduites, avec les mêmes noms, constantes et attributs, afin que la logique de
stratégie, de risque et de sécurité reste strictement identique.

Activation : `python nkap_cloud.py` avec `METAAPI_JETON` et `METAAPI_COMPTE_ID` dans `.env`.
"""
from __future__ import annotations

import asyncio
import atexit
import logging
import math
import sys
import threading
import time
import types
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar, Protocol, TypeVar

import numpy as np

UN_JOUR = timedelta(days=1)
T = TypeVar("T")


class ErreurOrdre(Exception):
    """Refus explicite d'un ordre par le courtier, avec le code de retour MT5."""

    def __init__(self, message: str, code: int, code_texte: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.code_texte = code_texte


class Passerelle(Protocol):
    """Accès synchrone au compte, au format des modèles MetaApi (dictionnaires)."""

    def connecter(self) -> None: ...
    def compte(self) -> dict[str, Any]: ...
    def positions(self) -> list[dict[str, Any]]: ...
    def position(self, identifiant: str) -> dict[str, Any] | None: ...
    def symboles(self) -> list[str]: ...
    def specification(self, symbole: str) -> dict[str, Any]: ...
    def prix(self, symbole: str) -> dict[str, Any]: ...
    def bougies(self, symbole: str, periode: str, limite: int) -> list[dict[str, Any]]: ...
    def marge(self, ordre: dict[str, Any]) -> dict[str, Any]: ...
    def transactions(self, debut: datetime, fin: datetime) -> list[dict[str, Any]]: ...
    def ouvrir(self, sens: str, symbole: str, volume: float, stop: float, cible: float | None,
               options: dict[str, Any]) -> dict[str, Any]: ...
    def modifier(self, identifiant: str, stop: float | None, cible: float | None) -> dict[str, Any]: ...
    def fermer(self, identifiant: str, options: dict[str, Any]) -> dict[str, Any]: ...


def _horodatage(valeur: Any) -> float:
    """Convertit une date MetaApi (datetime ou texte ISO) en secondes UTC."""
    if isinstance(valeur, datetime):
        return (valeur if valeur.tzinfo else valeur.replace(tzinfo=UTC)).timestamp()
    if isinstance(valeur, str) and valeur:
        return _horodatage(datetime.fromisoformat(valeur))
    return 0.0


def _date(valeur: Any) -> datetime:
    return datetime.fromtimestamp(_horodatage(valeur), UTC)


def _entier(valeur: Any) -> int | str:
    texte = str(valeur or "0")
    return int(texte) if texte.isdigit() else texte


class ModuleMetaApi(types.ModuleType):
    """Objet installé à la place de `MetaTrader5` dans `sys.modules`."""

    TIMEFRAME_M15, TIMEFRAME_M30 = 15, 30
    TIMEFRAME_H1, TIMEFRAME_H4, TIMEFRAME_D1 = 16385, 16388, 16408
    _PERIODES: ClassVar[dict[int, tuple[str, timedelta]]] = {
        15: ("15m", timedelta(minutes=15)), 30: ("30m", timedelta(minutes=30)),
        16385: ("1h", timedelta(hours=1)), 16388: ("4h", timedelta(hours=4)), 16408: ("1d", UN_JOUR)}
    ORDER_TYPE_BUY, ORDER_TYPE_SELL = 0, 1
    POSITION_TYPE_BUY, POSITION_TYPE_SELL = 0, 1
    ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN = 0, 1, 2
    ORDER_TIME_GTC = 0
    TRADE_ACTION_DEAL, TRADE_ACTION_SLTP = 1, 6
    TRADE_RETCODE_PLACED, TRADE_RETCODE_DONE, TRADE_RETCODE_DONE_PARTIAL = 10008, 10009, 10010
    TRADE_RETCODE_INVALID, TRADE_RETCODE_INVALID_VOLUME = 10013, 10014
    TRADE_RETCODE_INVALID_STOPS, TRADE_RETCODE_NO_MONEY = 10016, 10019
    ACCOUNT_TRADE_MODE_DEMO, ACCOUNT_TRADE_MODE_CONTEST, ACCOUNT_TRADE_MODE_REAL = 0, 1, 2
    DEAL_ENTRY_IN, DEAL_ENTRY_OUT, DEAL_ENTRY_INOUT, DEAL_ENTRY_OUT_BY = 0, 1, 2, 3

    _MODES_COMPTE: ClassVar[dict[str, int]] = {"ACCOUNT_TRADE_MODE_DEMO": 0, "ACCOUNT_TRADE_MODE_CONTEST": 1,
                     "ACCOUNT_TRADE_MODE_REAL": 2}
    _TYPES_TRANSACTION: ClassVar[dict[str, int]] = {"DEAL_TYPE_BUY": 0, "DEAL_TYPE_SELL": 1, "DEAL_TYPE_BALANCE": 2,
                          "DEAL_TYPE_CREDIT": 3, "DEAL_TYPE_CHARGE": 4, "DEAL_TYPE_CORRECTION": 5,
                          "DEAL_TYPE_BONUS": 6, "DEAL_TYPE_COMMISSION": 7}
    _ENTREES: ClassVar[dict[str, int]] = {"DEAL_ENTRY_IN": 0, "DEAL_ENTRY_OUT": 1, "DEAL_ENTRY_INOUT": 2, "DEAL_ENTRY_OUT_BY": 3}
    _SUCCES: ClassVar[frozenset[str]] = frozenset({"ERR_NO_ERROR", "TRADE_RETCODE_DONE", "TRADE_RETCODE_NO_CHANGES"})

    def __init__(self, passerelle: Passerelle, *, horloge: Callable[[], datetime] | None = None,
                 duree_cache: float = 60.0) -> None:
        super().__init__("MetaTrader5", "Accès MetaApi au format du module MetaTrader5.")
        self._passerelle = passerelle
        self._horloge = horloge or (lambda: datetime.now(UTC))
        self._duree_cache = duree_cache
        self._erreur: tuple[int, str] = (1, "succès")
        self._connecte = False
        self._symboles: tuple[float, frozenset[str]] | None = None
        self._specifications: dict[str, dict[str, Any]] = {}
        self._bougies: dict[str, tuple[float, int, list[dict[str, Any]]]] = {}
        self._prix: dict[str, tuple[float, dict[str, Any]]] = {}

    # ---------- état et erreurs ----------
    def _echec(self, erreur: BaseException | str, code: int = -1) -> None:
        self._erreur = (code, str(erreur))

    def last_error(self) -> tuple[int, str]:
        return self._erreur

    def _appel(self, fonction: Callable[[], T]) -> T | None:
        try:
            resultat = fonction()
        except Exception as erreur:  # noqa: BLE001 : MT5 signale ses erreurs par None
            self._echec(erreur)
            return None
        self._erreur = (1, "succès")
        return resultat

    # ---------- connexion ----------
    def initialize(self, login: int = 0, password: str = "", server: str = "", timeout: int = 0,
                   path: str = "", **_: Any) -> bool:
        """Ouvre la connexion MetaApi. Le mot de passe MT5 reste chez MetaApi et n'est pas utilisé."""
        del password, timeout, path
        if self._appel(self._passerelle.connecter) is None and self._erreur[0] < 0:
            return False
        compte = self.account_info()
        if compte is None:
            return False
        if login and compte.login != login:
            self._echec("Le compte MetaApi ne correspond pas au login configuré.", -6)
            return False
        if server and compte.server.casefold() != server.casefold():
            self._echec("Le compte MetaApi ne correspond pas au serveur configuré.", -6)
            return False
        self._connecte = True
        return True

    def shutdown(self) -> None:
        """La connexion cloud reste ouverte entre deux passages ; elle se ferme à la sortie."""

    def terminal_info(self) -> None:
        """Aucun terminal local : le suivi graphique dans MT5 est désactivé."""

    # ---------- compte ----------
    def account_info(self) -> types.SimpleNamespace | None:
        brut = self._appel(self._passerelle.compte)
        if brut is None:
            return None
        return types.SimpleNamespace(
            login=int(brut.get("login") or 0), server=str(brut.get("server", "")),
            name=brut.get("name", ""), currency=str(brut.get("currency", "")),
            balance=float(brut.get("balance", 0.0)), equity=float(brut.get("equity", 0.0)),
            margin=float(brut.get("margin", 0.0)), margin_free=float(brut.get("freeMargin", 0.0)),
            margin_level=float(brut.get("marginLevel") or 0.0),
            leverage=int(brut.get("leverage") or 0), credit=float(brut.get("credit") or 0.0),
            trade_allowed=bool(brut.get("tradeAllowed", False)),
            # Un type inconnu est traité comme réel : il exige alors la confirmation explicite.
            trade_mode=self._MODES_COMPTE.get(str(brut.get("type", "")), self.ACCOUNT_TRADE_MODE_REAL),
        )

    # ---------- symboles ----------
    def _liste_symboles(self) -> frozenset[str]:
        maintenant = time.monotonic()
        if self._symboles is None or maintenant - self._symboles[0] > 3600:
            self._symboles = (maintenant, frozenset(self._passerelle.symboles()))
        return self._symboles[1]

    def _specification(self, symbole: str) -> dict[str, Any]:
        if symbole not in self._specifications:
            self._specifications[symbole] = self._passerelle.specification(symbole)
        return self._specifications[symbole]

    def _cotation(self, symbole: str) -> dict[str, Any]:
        maintenant = time.monotonic()
        memoire = self._prix.get(symbole)
        if memoire is None or maintenant - memoire[0] > 2:
            memoire = (maintenant, self._passerelle.prix(symbole))
            self._prix[symbole] = memoire
        return memoire[1]

    def symbols_get(self, group: str = "*") -> tuple[types.SimpleNamespace, ...] | None:
        prefixe = group.rstrip("*")
        noms = self._appel(self._liste_symboles)
        if noms is None:
            return None
        return tuple(types.SimpleNamespace(name=n) for n in sorted(noms) if n.startswith(prefixe))

    def symbol_select(self, symbole: str, visible: bool = True) -> bool:
        del visible
        noms = self._appel(self._liste_symboles)
        return bool(noms and symbole in noms)

    def symbol_info(self, symbole: str) -> types.SimpleNamespace | None:
        noms = self._appel(self._liste_symboles)
        if not noms or symbole not in noms:
            return None

        def lire() -> types.SimpleNamespace:
            spec = self._specification(symbole)
            cotation = self._cotation(symbole)
            point = float(spec.get("point") or spec.get("tickSize") or 0.0)
            modes = spec.get("fillingModes") or []
            ecart = float(cotation.get("ask", 0.0)) - float(cotation.get("bid", 0.0))
            return types.SimpleNamespace(
                name=symbole, digits=int(spec.get("digits") or 0), point=point,
                trade_tick_size=float(spec.get("tickSize") or point),
                trade_tick_value=float(cotation.get("lossTickValue") or 0.0),
                trade_tick_value_loss=float(cotation.get("lossTickValue") or 0.0),
                trade_tick_value_profit=float(cotation.get("profitTickValue") or 0.0),
                trade_contract_size=float(spec.get("contractSize") or 0.0),
                volume_min=float(spec.get("minVolume") or 0.0),
                volume_max=float(spec.get("maxVolume") or 0.0),
                volume_step=float(spec.get("volumeStep") or 0.0),
                filling_mode=(1 if "SYMBOL_FILLING_FOK" in modes else 0)
                | (2 if "SYMBOL_FILLING_IOC" in modes else 0),
                spread=round(ecart / point) if point > 0 else 0,
                trade_mode=spec.get("tradeMode", ""),
                currency_profit=spec.get("profitCurrency", ""),
            )

        return self._appel(lire)

    def symbol_info_tick(self, symbole: str) -> types.SimpleNamespace | None:
        cotation = self._appel(lambda: self._cotation(symbole))
        if cotation is None:
            return None
        return types.SimpleNamespace(bid=float(cotation.get("bid", 0.0)), ask=float(cotation.get("ask", 0.0)),
                                     time=int(_horodatage(cotation.get("time"))))

    # ---------- bougies ----------
    def copy_rates_from_pos(self, symbole: str, periode: int, debut: int, nombre: int) -> np.ndarray | None:
        """Bougies comme MT5 : la position 0 est la bougie en cours, 1 la dernière clôturée."""
        if periode not in self._PERIODES:
            self._echec("Seules les périodes M15, M30, H1, H4 et D1 sont disponibles via MetaApi.", -2)
            return None
        nom_periode, duree = self._PERIODES[periode]
        if debut < 0 or nombre <= 0:
            self._echec("Position ou nombre de bougies invalide.", -2)
            return None
        bougies = self._appel(lambda: self._lire_bougies(symbole, nom_periode, min(1000, debut + nombre + 2)))
        if bougies is None:
            return None
        maintenant = self._horloge()
        cloturees = [b for b in bougies if _date(b["time"]) + duree <= maintenant]
        en_cours = [b for b in bougies if _date(b["time"]) + duree > maintenant][-1:]
        serie = cloturees + en_cours
        fin = len(serie) - debut if en_cours else len(cloturees) - debut + 1
        choix = serie[max(0, fin - nombre):max(0, fin)]
        tableau = np.zeros(len(choix), dtype=[("time", "i8"), ("open", "f8"), ("high", "f8"), ("low", "f8"),
                                              ("close", "f8"), ("tick_volume", "i8"), ("spread", "i4"),
                                              ("real_volume", "i8")])
        for i, bougie in enumerate(choix):
            tableau[i] = (int(_horodatage(bougie["time"])), bougie["open"], bougie["high"], bougie["low"],
                          bougie["close"], int(bougie.get("tickVolume") or 0), int(bougie.get("spread") or 0),
                          int(bougie.get("volume") or 0))
        return tableau

    def _lire_bougies(self, symbole: str, periode: str, limite: int) -> list[dict[str, Any]]:
        maintenant = time.monotonic()
        cle = f"{symbole}|{periode}"
        memoire = self._bougies.get(cle)
        if memoire is None or memoire[1] < limite or maintenant - memoire[0] > self._duree_cache:
            liste = sorted(self._passerelle.bougies(symbole, periode, limite), key=lambda b: _horodatage(b["time"]))
            memoire = (maintenant, limite, liste)
            self._bougies[cle] = memoire
        return memoire[2]

    # ---------- positions et historique ----------
    def _position(self, brut: dict[str, Any]) -> types.SimpleNamespace:
        profit = brut.get("unrealizedProfit", brut.get("profit", 0.0))
        return types.SimpleNamespace(
            ticket=_entier(brut.get("id")), identifier=_entier(brut.get("id")), symbol=brut.get("symbol", ""),
            type=self.POSITION_TYPE_BUY if brut.get("type") == "POSITION_TYPE_BUY" else self.POSITION_TYPE_SELL,
            magic=int(brut.get("magic") or 0), volume=float(brut.get("volume", 0.0)),
            price_open=float(brut.get("openPrice", 0.0)), price_current=float(brut.get("currentPrice", 0.0)),
            sl=float(brut.get("stopLoss") or 0.0), tp=float(brut.get("takeProfit") or 0.0),
            profit=float(profit or 0.0), swap=float(brut.get("swap") or 0.0),
            comment=brut.get("comment") or "", time=int(_horodatage(brut.get("time"))),
        )

    def positions_get(self, symbol: str | None = None, **_: Any) -> tuple[types.SimpleNamespace, ...] | None:
        brutes = self._appel(self._passerelle.positions)
        if brutes is None:
            return None
        return tuple(self._position(p) for p in brutes if symbol is None or p.get("symbol") == symbol)

    def history_deals_get(self, debut: datetime, fin: datetime, **_: Any) -> tuple[types.SimpleNamespace, ...] | None:
        brutes = self._appel(lambda: self._passerelle.transactions(debut, fin))
        if brutes is None:
            return None
        resultat = []
        for d in brutes:
            seconde = _horodatage(d.get("time"))
            resultat.append(types.SimpleNamespace(
                ticket=_entier(d.get("id")), order=_entier(d.get("orderId")),
                position_id=_entier(d.get("positionId")), symbol=d.get("symbol") or "",
                type=self._TYPES_TRANSACTION.get(str(d.get("type")), -1),
                entry=self._ENTREES.get(str(d.get("entryType")), -1), magic=int(d.get("magic") or 0),
                volume=float(d.get("volume") or 0.0), price=float(d.get("price") or 0.0),
                profit=float(d.get("profit") or 0.0), commission=float(d.get("commission") or 0.0),
                swap=float(d.get("swap") or 0.0), fee=0.0, comment=d.get("comment") or "",
                time=int(seconde), time_msc=int(seconde * 1000),
            ))
        return tuple(resultat)

    # ---------- calculs ----------
    def order_calc_profit(self, type_ordre: int, symbole: str, volume: float, ouverture: float,
                          cloture: float) -> float | None:
        """Résultat en devise du compte, à partir de la valeur du tick fournie par le courtier."""
        def calculer() -> float:
            spec = self._specification(symbole)
            cotation = self._cotation(symbole)
            taille = float(spec.get("tickSize") or spec.get("point") or 0.0)
            ecart = cloture - ouverture if type_ordre == self.ORDER_TYPE_BUY else ouverture - cloture
            valeur = float(cotation.get("profitTickValue" if ecart > 0 else "lossTickValue") or 0.0)
            if taille <= 0 or valeur <= 0:
                raise ValueError(f"Valeur du tick indisponible pour {symbole}.")
            return ecart / taille * valeur * volume

        return self._appel(calculer)

    def order_calc_margin(self, type_ordre: int, symbole: str, volume: float, prix: float) -> float | None:
        def calculer() -> float:
            reponse = self._passerelle.marge({
                "symbol": symbole, "volume": volume, "openPrice": prix,
                "type": "ORDER_TYPE_BUY" if type_ordre == self.ORDER_TYPE_BUY else "ORDER_TYPE_SELL",
            })
            if reponse.get("margin") is None:
                raise ValueError(f"Marge non calculable pour {symbole}.")
            return float(reponse["margin"])

        return self._appel(calculer)

    def order_check(self, demande: dict[str, Any]) -> types.SimpleNamespace | None:
        """Contrôle local avant envoi : MetaApi ne propose pas d'équivalent à `order_check`."""
        info = self.symbol_info(demande.get("symbol", ""))
        if info is None:
            return types.SimpleNamespace(retcode=self.TRADE_RETCODE_INVALID, comment="symbole indisponible")
        if info.trade_mode == "SYMBOL_TRADE_MODE_DISABLED":
            return types.SimpleNamespace(retcode=self.TRADE_RETCODE_INVALID, comment="négociation désactivée")
        volume = float(demande.get("volume", 0.0))
        pas = info.volume_step
        if (pas <= 0 or not info.volume_min <= volume <= info.volume_max
                or abs(volume / pas - round(volume / pas)) > 1e-6):
            return types.SimpleNamespace(retcode=self.TRADE_RETCODE_INVALID_VOLUME, comment="volume invalide")
        if demande.get("action") == self.TRADE_ACTION_DEAL and not demande.get("position"):
            stop = float(demande.get("sl") or 0.0)
            if not math.isfinite(stop) or stop <= 0:
                return types.SimpleNamespace(retcode=self.TRADE_RETCODE_INVALID_STOPS, comment="ordre sans stop")
            marge = self.order_calc_margin(demande["type"], demande["symbol"], volume, float(demande["price"]))
            compte = self.account_info()
            if marge is None or compte is None or marge > compte.margin_free:
                return types.SimpleNamespace(retcode=self.TRADE_RETCODE_NO_MONEY, comment="marge insuffisante")
        return types.SimpleNamespace(retcode=0, comment="contrôle local réussi")

    # ---------- ordres ----------
    def order_send(self, demande: dict[str, Any]) -> types.SimpleNamespace | None:
        """Envoie l'ordre. `None` signale une issue inconnue (délai, coupure) : rien n'est rejoué."""
        action = demande.get("action")
        position = demande.get("position")
        options: dict[str, Any] = {"comment": str(demande.get("comment", ""))[:20]}
        if "magic" in demande:
            options["magic"] = int(demande["magic"])
        if "deviation" in demande:
            options["slippage"] = int(demande["deviation"])
        try:
            if action == self.TRADE_ACTION_DEAL and position:
                reponse = self._passerelle.fermer(str(position), options)
            elif action == self.TRADE_ACTION_DEAL:
                if not demande.get("sl"):
                    raise ErreurOrdre("ordre sans stop refusé", self.TRADE_RETCODE_INVALID_STOPS)
                sens = "achat" if demande.get("type") == self.ORDER_TYPE_BUY else "vente"
                reponse = self._passerelle.ouvrir(sens, demande["symbol"], float(demande["volume"]),
                                                  float(demande["sl"]), float(demande.get("tp") or 0) or None,
                                                  options)
            elif action == self.TRADE_ACTION_SLTP and position:
                reponse = self._passerelle.modifier(str(position), float(demande.get("sl") or 0) or None,
                                                    float(demande.get("tp") or 0) or None)
            else:
                raise ErreurOrdre("demande non prise en charge", self.TRADE_RETCODE_INVALID)
        except ErreurOrdre as refus:
            self._erreur = (refus.code, refus.message)
            return types.SimpleNamespace(retcode=refus.code, order=0, deal=0, volume=0.0, price=0.0,
                                         comment=refus.message)
        except Exception as erreur:  # noqa: BLE001 : issue inconnue, l'appelant ne rejoue pas l'ordre
            self._echec(erreur)
            return None
        texte = str(reponse.get("stringCode", ""))
        code = self.TRADE_RETCODE_DONE if texte in self._SUCCES else int(reponse.get("numericCode") or 0)
        prix = float(demande.get("price") or 0.0)
        message = str(reponse.get("message", ""))
        identifiant = reponse.get("positionId")
        if code == self.TRADE_RETCODE_DONE and action == self.TRADE_ACTION_DEAL and not position and identifiant:
            ouverte = self._appel(lambda: self._passerelle.position(str(identifiant)))
            if ouverte:
                prix = float(ouverte.get("openPrice") or prix)
                # Sans le bon magic, le robot ne reconnaîtrait plus sa position (limites et sorties).
                if "magic" in options and int(ouverte.get("magic") or 0) != options["magic"]:
                    message += f" · magic {ouverte.get('magic')} au lieu de {options['magic']}"
                    logging.getLogger("robot").warning(
                        "Position %s ouverte avec le magic %s au lieu de %s : règle le magic du compte "
                        "dans MetaApi, sinon Nkap ne gère pas cette position.",
                        identifiant, ouverte.get("magic"), options["magic"])
        return types.SimpleNamespace(retcode=code, order=_entier(reponse.get("orderId")), deal=0,
                                     volume=float(demande.get("volume") or 0.0), price=prix,
                                     comment=message)


class PasserelleMetaApi:
    """Passerelle réelle : le SDK MetaApi (asynchrone) tourne dans un fil dédié."""

    def __init__(self, jeton: str, compte_id: str, *, delai: float = 120.0,
                 fabrique: Callable[[str], Any] | None = None) -> None:
        if not jeton or not compte_id:
            raise ValueError("METAAPI_JETON et METAAPI_COMPTE_ID sont requis.")
        self._jeton = jeton
        self._compte_id = compte_id
        self._delai = delai
        self._fabrique = fabrique
        self._api: Any = None
        self._compte: Any = None
        self._connexion: Any = None
        self._verrou = threading.Lock()
        self._boucle = asyncio.new_event_loop()
        threading.Thread(target=self._boucle.run_forever, name="metaapi", daemon=True).start()
        atexit.register(self.fermer_session)

    def _executer(self, fonction: Callable[[], Awaitable[Any]]) -> Any:
        async def sur_boucle() -> Any:
            return await fonction()

        return asyncio.run_coroutine_threadsafe(sur_boucle(), self._boucle).result(self._delai)

    def connecter(self) -> None:
        with self._verrou:
            if self._connexion is None:
                self._executer(self._ouvrir)

    async def _ouvrir(self) -> None:
        if self._fabrique is None:
            from metaapi_cloud_sdk import MetaApi

            self._api = MetaApi(self._jeton)
        else:
            self._api = self._fabrique(self._jeton)
        compte = await self._api.metatrader_account_api.get_account(self._compte_id)
        if compte.state != "DEPLOYED":
            raise ConnectionError(f"Compte MetaApi à l'état {compte.state} : déploie-le dans le tableau MetaApi.")
        await compte.wait_connected()
        connexion = compte.get_rpc_connection()
        await connexion.connect()
        await connexion.wait_synchronized()
        self._compte, self._connexion = compte, connexion

    def fermer_session(self) -> None:
        if self._connexion is None:
            return

        async def fermer() -> None:
            await self._connexion.close()
            if self._api is not None:
                self._api.close()

        try:
            self._executer(fermer)
        except Exception as erreur:  # noqa: BLE001 : fermeture au mieux à la sortie du programme
            logging.getLogger("robot").debug("Fermeture MetaApi incomplète : %s", erreur)
        self._connexion = None

    def _rpc(self, nom: str, *args: Any) -> Any:
        self.connecter()
        return self._executer(lambda: getattr(self._connexion, nom)(*args))

    def compte(self) -> dict[str, Any]:
        return dict(self._rpc("get_account_information"))

    def positions(self) -> list[dict[str, Any]]:
        return list(self._rpc("get_positions"))

    def position(self, identifiant: str) -> dict[str, Any] | None:
        try:
            return dict(self._rpc("get_position", identifiant))
        except Exception:  # noqa: BLE001 : position introuvable ou déjà fermée
            return None

    def symboles(self) -> list[str]:
        return list(self._rpc("get_symbols"))

    def specification(self, symbole: str) -> dict[str, Any]:
        return dict(self._rpc("get_symbol_specification", symbole))

    def prix(self, symbole: str) -> dict[str, Any]:
        return dict(self._rpc("get_symbol_price", symbole))

    def bougies(self, symbole: str, periode: str, limite: int) -> list[dict[str, Any]]:
        self.connecter()
        return list(self._executer(lambda: self._compte.get_historical_candles(symbole, periode, None, limite)))

    def marge(self, ordre: dict[str, Any]) -> dict[str, Any]:
        return dict(self._rpc("calculate_margin", ordre))

    def transactions(self, debut: datetime, fin: datetime) -> list[dict[str, Any]]:
        resultat: list[dict[str, Any]] = []
        while True:
            page = self._rpc("get_deals_by_time_range", debut, fin, len(resultat), 1000)
            transactions = list(page.get("deals") or [])
            resultat.extend(transactions)
            if len(transactions) < 1000:
                return resultat

    def _ordre(self, appel: Callable[[], Awaitable[Any]]) -> dict[str, Any]:
        self.connecter()
        try:
            return dict(self._executer(appel))
        except Exception as erreur:
            # Le SDK lève TradeException (numericCode, stringCode) pour un refus explicite.
            if hasattr(erreur, "numericCode") and hasattr(erreur, "stringCode"):
                raise ErreurOrdre(str(erreur), int(erreur.numericCode or -1), str(erreur.stringCode)) from erreur
            raise

    def ouvrir(self, sens: str, symbole: str, volume: float, stop: float, cible: float | None,
               options: dict[str, Any]) -> dict[str, Any]:
        methode = "create_market_buy_order" if sens == "achat" else "create_market_sell_order"
        return self._ordre(lambda: getattr(self._connexion, methode)(symbole, volume, stop, cible, options))

    def modifier(self, identifiant: str, stop: float | None, cible: float | None) -> dict[str, Any]:
        return self._ordre(lambda: self._connexion.modify_position(identifiant, stop, cible))

    def fermer(self, identifiant: str, options: dict[str, Any]) -> dict[str, Any]:
        return self._ordre(lambda: self._connexion.close_position(identifiant, options))


def installer(passerelle: Passerelle, **options: Any) -> ModuleMetaApi:
    """Remplace `MetaTrader5` avant tout import du robot."""
    if any(nom in sys.modules for nom in ("courtier", "robot", "automatique")):
        raise RuntimeError("Installe MetaApi avant d'importer le robot.")
    module = ModuleMetaApi(passerelle, **options)
    sys.modules["MetaTrader5"] = module
    return module
