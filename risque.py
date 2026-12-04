"""Taille de position au risque configuré et arrêt automatique en cas de grosse perte."""
import json
import math
import os
import re
from datetime import datetime

import config as C


def taille_position(capital: float, distance_stop: float, info, *,
                    perte_par_lot: float | None = None,
                    budget: float | None = None) -> tuple[float, str]:
    """Volume en lots pour perdre au plus RISQUE_PAR_TRADE du capital si le stop est touché.

    `info` = mt5.symbol_info(symbole). Fonctionne pour les comptes standard ET cent,
    car la valeur du tick est donnée dans la devise du compte (USD ou USC).
    `budget` plafonne en plus la perte au stop, par exemple au risque total encore disponible.
    """
    if distance_stop <= 0 or info.volume_step <= 0:
        return 0.0, "données du symbole invalides"

    if perte_par_lot is None:
        if info.trade_tick_size <= 0 or info.trade_tick_value <= 0:
            return 0.0, "données du symbole invalides"
        perte_par_lot = distance_stop / info.trade_tick_size * info.trade_tick_value
    if not math.isfinite(perte_par_lot) or perte_par_lot <= 0:
        return 0.0, "perte au stop indisponible"
    risque_max = capital * C.RISQUE_PAR_TRADE
    if budget is not None:
        if not math.isfinite(budget) or budget <= 0:
            return 0.0, "risque total engagé : aucun budget disponible"
        risque_max = min(risque_max, budget)
    pas = info.volume_step

    volume = math.floor(risque_max / perte_par_lot / pas) * pas
    decimales = max(0, -int(math.floor(math.log10(pas))))
    volume = round(min(volume, info.volume_max), decimales)

    if volume < info.volume_min:
        perte_mini = info.volume_min * perte_par_lot
        return 0.0, (f"position minimale trop risquée : {perte_mini:.2f} de perte possible "
                     f"pour {risque_max:.2f} autorisés")
    return volume, "ok"


def paire(symbole: str) -> tuple[str, str | None]:
    """Devise de base et devise de cotation : EURUSDc → (EUR, USD), #BTCUSD → (BTC, USD)."""
    nom = symbole.lstrip("#")
    if nom.endswith("c") and nom[:-1].isupper():
        nom = nom[:-1]
    lettres = re.sub(r"[^A-Z]", "", nom.upper())
    if len(lettres) >= 6 and not lettres.endswith("OIL"):
        return lettres[:3], lettres[3:6]
    return lettres, None


def expositions(symbole: str, achat: bool) -> set[tuple[str, str]]:
    """Paris pris par une position : vendre EURUSD, c'est « EUR en baisse » et « USD en hausse »."""
    base, cotation = paire(symbole)
    paris = {(base, "hausse" if achat else "baisse")}
    if cotation:
        paris.add((cotation, "baisse" if achat else "hausse"))
    return paris


def conflit_exposition(positions, symbole: str, achat: bool, maximum: int) -> str | None:
    """Motif de refus si la nouvelle position répète un pari déjà engagé `maximum` fois."""
    ouvertes = [expositions(p.symbol, p.type == 0) for p in positions]
    for devise, sens in sorted(expositions(symbole, achat)):
        engagees = [p.symbol for p, paris in zip(positions, ouvertes, strict=True) if (devise, sens) in paris]
        if len(engagees) >= maximum:
            return (f"même pari déjà engagé : {devise} en {sens} via {', '.join(engagees)} "
                    f"(au plus {maximum} position(s) par devise et par sens)")
    return None


def debut_protection(cle: str, maintenant: datetime) -> datetime:
    """Moment où la protection de la journée a démarré pour ce compte.

    Les résultats antérieurs ne comptent pas : au premier passage, ce moment est enregistré
    dans etat.json et un éventuel blocage déjà posé ce jour-là est levé.
    """
    etat = _lire_etat()
    compte = etat.setdefault(cle, {})
    try:
        return datetime.fromisoformat(compte["protection_depuis"])
    except (KeyError, TypeError, ValueError):
        compte["protection_depuis"] = maintenant.isoformat()
        compte.pop("jour", None)
        _ecrire_etat(etat)
        return maintenant


def protection_jour(cle: str, jour: str, resultat: float | None, capital: float,
                    trades: int = 0) -> tuple[bool, str]:
    """Bloque les nouvelles entrées jusqu'au lendemain après une perte ou un gain rendu.

    `resultat` = résultat réalisé du jour + latent des positions du robot. Le meilleur
    résultat de la journée est conservé dans etat.json ; une fois déclenché, le blocage
    tient jusqu'au jour suivant (heure de Douala). La protection des gains rendus n'agit
    qu'après `C.TRADES_MIN_JOUR` trades fermés dans la journée ; la limite de perte, toujours.
    """
    if resultat is None or not math.isfinite(resultat):
        return True, "résultat du jour indisponible : nouvelles entrées suspendues"
    depart = capital - resultat
    if not math.isfinite(depart) or depart <= 0:
        return True, "capital de début de journée invalide : nouvelles entrées suspendues"
    etat = _lire_etat()
    compte = etat.setdefault(cle, {})
    suivi = compte.get("jour") if isinstance(compte.get("jour"), dict) else None
    if suivi is None or suivi.get("date") != jour:
        suivi = {"date": jour, "pic": 0.0, "verrou": None}
    suivi["pic"] = max(float(suivi.get("pic", 0.0)), resultat)
    if suivi.get("verrou") is None:
        if C.PERTE_JOUR > 0 and resultat <= -depart * C.PERTE_JOUR:
            suivi["verrou"] = (f"perte du jour {resultat:.2f} (au moins {C.PERTE_JOUR:.0%} du capital) : "
                               "plus de nouvelle entrée aujourd'hui")
        elif (C.GAINS_RENDUS > 0 and trades >= C.TRADES_MIN_JOUR and suivi["pic"] > 0
              and suivi["pic"] >= depart * C.GAIN_MIN_PROTEGE and resultat <= suivi["pic"] * (1 - C.GAINS_RENDUS)):
            suivi["verrou"] = (f"gains protégés : la journée est passée de +{suivi['pic']:.2f} à "
                               f"{resultat:+.2f} ; plus de nouvelle entrée aujourd'hui")
    compte["jour"] = suivi
    _ecrire_etat(etat)
    return (True, suivi["verrou"]) if suivi["verrou"] else (False, "ok")


def _lire_etat() -> dict:
    if os.path.exists(C.FICHIER_ETAT):
        with open(C.FICHIER_ETAT, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _ecrire_etat(etat: dict) -> None:
    with open(C.FICHIER_ETAT, "w", encoding="utf-8") as f:
        json.dump(etat, f, indent=2)


def arret_urgence(nom_courtier: str, capital: float) -> tuple[bool, str]:
    """Bloque les nouveaux trades si le capital a perdu plus de 20 % depuis le départ."""
    if capital <= 0:
        return True, "compte vide"

    etat = _lire_etat()
    depart = etat.get(nom_courtier, {}).get("capital_depart")
    if depart is None:
        etat.setdefault(nom_courtier, {})["capital_depart"] = capital
        _ecrire_etat(etat)
        return False, f"capital de départ enregistré : {capital:.2f}"

    if capital < depart * C.SEUIL_ARRET:
        return True, (f"capital {capital:.2f} sous {C.SEUIL_ARRET:.0%} du départ ({depart:.2f}). "
                      f"Analyse, puis supprime etat.json pour relancer.")
    return False, "ok"
