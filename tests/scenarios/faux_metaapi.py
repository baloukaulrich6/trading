"""Fausse passerelle MetaApi : compte Cent HFM fictif, bougies D1 inventées."""
from datetime import UTC, datetime, timedelta

import numpy as np

MAINTENANT = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)

# symbole : (prix, volatilité, décimales, taille du tick, valeur du tick par lot en USC)
SYMBOLES = {"EURUSDc": (1.09, 0.004, 5, 0.00001, 1.0), "XAUUSDc": (2650.0, 0.01, 2, 0.01, 1.0)}


def bougies(prix: float, volatilite: float, nombre: int = 500) -> list[dict]:
    hasard = np.random.default_rng(11)
    cloture = prix * np.exp(np.cumsum(hasard.normal(0, volatilite, nombre)))
    cloture *= prix / cloture[-1]
    ouverture = np.r_[cloture[0], cloture[:-1]]
    premiere = datetime(2026, 11, 29, 22, 0, tzinfo=UTC) - timedelta(days=nombre - 1)
    return [{"time": premiere + timedelta(days=i), "open": float(o), "close": float(c),
             "high": float(max(o, c) * (1 + volatilite / 3)), "low": float(min(o, c) * (1 - volatilite / 3)),
             "tickVolume": 1000} for i, (o, c) in enumerate(zip(ouverture, cloture, strict=True))]


class FaussePasserelle:
    def __init__(self, type_compte: str = "ACCOUNT_TRADE_MODE_DEMO", capital: float = 2000.0) -> None:
        self.infos = {"login": 12345, "server": "HFMarketsSV-Demo2", "currency": "USC", "balance": capital,
                      "equity": capital, "margin": 0.0, "freeMargin": capital, "leverage": 1000,
                      "type": type_compte, "tradeAllowed": True}
        self.ouvertes: list[dict] = []
        self.ordres: list[tuple] = []
        self.appels_bougies = 0
        self.periodes: list[str] = []
        self.refus: Exception | None = None

    def connecter(self) -> None:
        pass

    def compte(self) -> dict:
        return dict(self.infos)

    def positions(self) -> list[dict]:
        return [dict(p) for p in self.ouvertes]

    def position(self, identifiant: str) -> dict | None:
        return next((dict(p) for p in self.ouvertes if str(p["id"]) == identifiant), None)

    def symboles(self) -> list[str]:
        return [*SYMBOLES, "BTCUSD"]

    def specification(self, symbole: str) -> dict:
        _, _, decimales, tick, _ = SYMBOLES[symbole]
        return {"symbol": symbole, "digits": decimales, "point": tick, "tickSize": tick, "minVolume": 0.01,
                "maxVolume": 100.0, "volumeStep": 0.01, "fillingModes": ["SYMBOL_FILLING_IOC"],
                "contractSize": 1000.0, "tradeMode": "SYMBOL_TRADE_MODE_FULL"}

    def prix(self, symbole: str) -> dict:
        prix, _, _, tick, valeur = SYMBOLES[symbole]
        return {"symbol": symbole, "bid": prix, "ask": prix + 10 * tick, "profitTickValue": valeur,
                "lossTickValue": valeur, "time": MAINTENANT}

    def bougies(self, symbole: str, periode: str, limite: int) -> list[dict]:
        self.appels_bougies += 1
        self.periodes.append(periode)
        prix, volatilite, *_ = SYMBOLES[symbole]
        return bougies(prix, volatilite)[-limite:]

    def marge(self, ordre: dict) -> dict:
        return {"margin": ordre["volume"] * 2.0}

    def transactions(self, debut: datetime, fin: datetime) -> list[dict]:
        return [{"id": "77", "type": "DEAL_TYPE_SELL", "entryType": "DEAL_ENTRY_OUT", "symbol": "EURUSDc",
                 "magic": 20261121, "profit": 12.5, "commission": -0.5, "swap": -0.1, "time": debut}]

    def _enregistrer(self, *ordre: object) -> dict:
        if self.refus is not None:
            raise self.refus
        self.ordres.append(ordre)
        return {"numericCode": 10009, "stringCode": "TRADE_RETCODE_DONE", "message": "Request completed",
                "orderId": str(100 + len(self.ordres)), "positionId": str(500 + len(self.ordres))}

    def ouvrir(self, sens, symbole, volume, stop, cible, options):
        reponse = self._enregistrer("ouvrir", sens, symbole, volume, stop, cible, options)
        prix = self.prix(symbole)["ask" if sens == "achat" else "bid"]
        self.ouvertes.append({"id": reponse["positionId"], "symbol": symbole, "volume": volume,
                              "type": "POSITION_TYPE_BUY" if sens == "achat" else "POSITION_TYPE_SELL",
                              "openPrice": prix, "stopLoss": stop, "takeProfit": cible,
                              "magic": options.get("magic", 0), "comment": options.get("comment", ""),
                              "profit": 0.0, "swap": 0.0, "time": MAINTENANT})
        return reponse

    def modifier(self, identifiant, stop, cible):
        return self._enregistrer("modifier", identifiant, stop, cible)

    def fermer(self, identifiant, options):
        return self._enregistrer("fermer", identifiant, options)
