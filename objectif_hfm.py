"""Objectif de solde HFM : les nouvelles entrées s'arrêtent quand la cible est atteinte.

La cible vaut 60 USD par défaut (NKAP_OBJECTIF_USD). L'échéance NKAP_OBJECTIF_DATE_FIN
est facultative. La cible peut être modifiée depuis le tableau ; ce choix est conservé
dans automatique.sqlite3 et prime sur .env jusqu'à la prochaine modification.
"""
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime
from math import isfinite
from pathlib import Path

from rapport import DOUALA

CIBLE_DEFAUT_USD = 60.0
CIBLE_MAXIMALE_USD = 1_000_000.0


@dataclass(frozen=True)
class Objectif:
    cible_usd: float
    date_fin: date | None = None

    @classmethod
    def configurer(cls) -> "Objectif | None":
        """Lit .env. `NKAP_OBJECTIF_USD=0` ou `non` désactive l'objectif."""
        cible = os.getenv("NKAP_OBJECTIF_USD", "").strip()
        fin = os.getenv("NKAP_OBJECTIF_DATE_FIN", "").strip()
        if cible.lower() in ("0", "non", "aucun"):
            return None
        montant = float(cible) if cible else CIBLE_DEFAUT_USD
        if not isfinite(montant) or montant <= 0:
            raise ValueError("NKAP_OBJECTIF_USD doit être un montant positif.")
        return cls(montant, date.fromisoformat(fin) if fin else None)


def valider_cible(valeur: object) -> float:
    """Contrôle une cible saisie dans le tableau."""
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        raise ValueError("Saisis un montant en dollars.")  # noqa: TRY004 : renvoyé en 400 au tableau
    montant = float(valeur)
    if not isfinite(montant) or not 0 < montant <= CIBLE_MAXIMALE_USD:
        raise ValueError("L'objectif doit être un montant positif en dollars.")
    return round(montant, 2)


class SuiviObjectif:
    def __init__(self, chemin: Path, objectif: Objectif) -> None:
        self.chemin = chemin
        with closing(sqlite3.connect(chemin)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS objectifs_hfm (
                    identite TEXT, fin TEXT, cible REAL, atteint INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (identite, fin, cible)
                )
            """)
            db.execute("CREATE TABLE IF NOT EXISTS reglages (cle TEXT PRIMARY KEY, valeur TEXT)")
            ligne = db.execute("SELECT valeur FROM reglages WHERE cle = 'objectif_usd'").fetchone()
        self.objectif = Objectif(float(ligne[0]), objectif.date_fin) if ligne else objectif

    def changer_cible(self, valeur: object) -> float:
        """Enregistre une nouvelle cible ; elle s'applique dès le passage suivant."""
        montant = valider_cible(valeur)
        with closing(sqlite3.connect(self.chemin)) as db, db:
            db.execute("INSERT OR REPLACE INTO reglages VALUES ('objectif_usd', ?)", (str(montant),))
        self.objectif = Objectif(montant, self.objectif.date_fin)
        return montant

    def observer(self, identite: str, balance: float, devise: str, maintenant: datetime) -> dict:
        objectif = self.objectif
        devise = devise.upper()
        facteur = {"USD": 1, "USC": 100}.get(devise)
        solde = balance / facteur if facteur and isfinite(balance) else None
        date_fin = objectif.date_fin.isoformat() if objectif.date_fin else ""
        cle = (identite, date_fin, objectif.cible_usd)
        with closing(sqlite3.connect(self.chemin)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO objectifs_hfm(identite, fin, cible) VALUES (?,?,?)", cle)
            atteint, = db.execute(
                "SELECT atteint FROM objectifs_hfm WHERE identite=? AND fin=? AND cible=?", cle
            ).fetchone()
            expire = objectif.date_fin is not None and maintenant.astimezone(DOUALA).date() > objectif.date_fin
            if not atteint and not expire and solde is not None and solde >= objectif.cible_usd:
                db.execute("UPDATE objectifs_hfm SET atteint=1 WHERE identite=? AND fin=? AND cible=?", cle)
                atteint = 1
        motif = None
        if atteint:
            motif = "Objectif de solde atteint : nouvelles entrées arrêtées. Relève l'objectif pour continuer."
        elif expire:
            motif = "Échéance de l’objectif dépassée : nouvelles entrées arrêtées."
        elif solde is None:
            motif = "Solde USD/USC indisponible : nouvelles entrées arrêtées."
        return {"cible_usd": objectif.cible_usd, "solde_usd": solde, "date_fin": date_fin or None,
                "atteint": bool(atteint), "bloque": motif is not None, "motif": motif}

    def verifier(self, courtier, compte) -> dict:
        return self.observer(f"{courtier.serveur.casefold()}:{courtier.login}", compte.balance,
                             compte.currency, datetime.now(UTC))
