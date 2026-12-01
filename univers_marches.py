"""Sélection des marchés du robot et des rapports."""
import os

import config as C

# Univers HFM par défaut : devises, métaux, énergie et cryptomonnaies.
# Un symbole absent du compte (par exemple sans version Cent) est simplement ignoré.
MARCHES_HFM = (
    "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCHF", "USDCAD", "NZDUSD",
    "EURJPY", "GBPJPY", "EURGBP", "AUDJPY",
    "XAUUSD", "XAGUSD",
    "USOIL", "UKOIL",
    "BTCUSD", "ETHUSD", "BCHUSD",
)


def marches(courtier: str) -> tuple[str, ...]:
    """Univers HFM configurable, avec les symboles de base sans suffixe."""
    if courtier != "HFM":
        return tuple(C.SYMBOLES)
    valeur = os.getenv("HFM_MARCHES", "").strip()
    valeurs = valeur.split(",") if valeur else MARCHES_HFM
    return tuple(dict.fromkeys(s.strip().upper() for s in valeurs if s.strip()))
