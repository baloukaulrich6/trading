"""Période des bougies modifiable à chaud et bascule programmée chaque jour.

La période choisie dans le tableau (ou par la bascule) est enregistrée dans
automatique.sqlite3 et s'applique au passage suivant, sans redémarrer le robot. La bascule
programmée (17:30 → M15 par défaut, heure de Douala) change la période une fois par jour ;
la période reste ensuite celle-ci jusqu'à ce que le propriétaire la modifie.
"""
import json
import logging
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, time
from pathlib import Path

import config as C
from rapport import DOUALA

log = logging.getLogger("robot")
BASCULE_DEFAUT = "17:30=M15"


def lire_bascule(texte: str) -> dict:
    """« 17:30=M15 » → {"actif": True, "heure": "17:30", "periode": "M15"} ; « non » désactive."""
    texte = (texte or "").strip().upper()
    if texte in ("NON", "0", "AUCUNE"):
        return {"actif": False, "heure": "17:30", "periode": "M15"}
    correspondance = re.fullmatch(r"(\d{1,2}:\d{2})\s*=\s*([A-Z0-9]+)", texte)
    if not correspondance:
        raise ValueError("NKAP_BASCULE doit ressembler à 17:30=M15, ou valoir non.")
    return valider_bascule({"actif": True, "heure": correspondance[1], "periode": correspondance[2]})


def valider_periode(valeur: object) -> str:
    if not isinstance(valeur, str) or valeur.strip().upper() not in C.DUREES_PERIODE:
        raise ValueError("Période inconnue : " + ", ".join(C.DUREES_PERIODE) + ".")
    return valeur.strip().upper()


def valider_bascule(valeur: object) -> dict:
    if not isinstance(valeur, dict) or not isinstance(valeur.get("actif"), bool):
        raise ValueError("Bascule invalide.")  # noqa: TRY004 : renvoyé en 400 au tableau
    heure = valeur.get("heure")
    try:
        if not isinstance(heure, str):
            raise ValueError  # noqa: TRY004 : même message que pour une heure invalide
        moment = time.fromisoformat(heure.strip().zfill(5))
    except ValueError:
        raise ValueError("Heure de bascule invalide (HH:MM).") from None
    return {"actif": valeur["actif"], "heure": moment.strftime("%H:%M"), "periode": valider_periode(valeur.get("periode"))}


class ReglagesRobot:
    def __init__(self, base: Path) -> None:
        self.base = base
        with closing(sqlite3.connect(base)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS reglages (cle TEXT PRIMARY KEY, valeur TEXT)")
            lignes = dict(db.execute("SELECT cle, valeur FROM reglages WHERE cle LIKE 'robot.%'").fetchall())
        if "robot.periode" in lignes:
            C.PERIODE = valider_periode(lignes["robot.periode"])
        self.bascule = (json.loads(lignes["robot.bascule"]) if "robot.bascule" in lignes
                        else lire_bascule(os.getenv("NKAP_BASCULE", BASCULE_DEFAUT)))
        self.derniere_bascule = lignes.get("robot.derniere_bascule")

    def _enregistrer(self, cle: str, valeur: str) -> None:
        with closing(sqlite3.connect(self.base)) as db, db:
            db.execute("INSERT OR REPLACE INTO reglages VALUES (?, ?)", (cle, valeur))

    def changer_periode(self, valeur: object, origine: str = "tableau") -> str:
        periode = valider_periode(valeur)
        if periode != C.PERIODE:
            log.info("Période des bougies : %s → %s (%s)", C.PERIODE, periode, origine)
        C.PERIODE = periode
        self._enregistrer("robot.periode", periode)
        return periode

    def changer_bascule(self, valeur: object) -> dict:
        self.bascule = valider_bascule(valeur)
        self._enregistrer("robot.bascule", json.dumps(self.bascule))
        return self.bascule

    def appliquer(self, maintenant: datetime) -> str | None:
        """Exécute la bascule programmée une fois par jour, à l'heure de Douala choisie."""
        if not self.bascule["actif"]:
            return None
        local = maintenant.astimezone(DOUALA)
        jour = local.date().isoformat()
        if self.derniere_bascule == jour or local.time() < time.fromisoformat(self.bascule["heure"]):
            return None
        self.derniere_bascule = jour
        self._enregistrer("robot.derniere_bascule", jour)
        self.changer_periode(self.bascule["periode"], origine="bascule de " + self.bascule["heure"])
        return self.bascule["periode"]

    def etat(self) -> dict:
        return {"periode": C.PERIODE, "periodes": list(C.DUREES_PERIODE), "bascule": self.bascule,
                "derniere_bascule": self.derniere_bascule}
