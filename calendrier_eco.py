"""Annonces économiques exportées par l'expert MT5 CalendrierNkap.mq5.

Le module Python MetaTrader5 n'expose pas le calendrier économique : l'expert l'écrit dans
le dossier commun de MT5 (Files/Nkap/calendrier.csv), avec les heures en UTC. Le robot n'ouvre
pas de nouvelle position quand une annonce à fort impact sur une devise du symbole tombe dans
la fenêtre NKAP_ANNONCES_MINUTES, avant ou après l'heure prévue.
"""
import csv
import io
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

FICHIER = Path("Files") / "Nkap" / "calendrier.csv"
IMPORTANCE_FORTE = 3          # CALENDAR_IMPORTANCE_HIGH dans MQL5
FRAICHEUR_MAX = timedelta(hours=2)
_METAUX_ENERGIE = ("XAU", "XAG", "XPT", "XPD", "USOIL", "UKOIL", "WTI", "BRENT")


@dataclass(frozen=True)
class Annonce:
    instant: datetime
    devise: str
    importance: int
    titre: str


def devises_du_symbole(symbole: str) -> set[str]:
    """Devises dont une annonce peut agiter le symbole : EURUSDc → {EUR, USD}, #BTCUSD → {BTC, USD}."""
    nom = symbole.lstrip("#")
    if nom.endswith("c") and nom[:-1].isupper():
        nom = nom[:-1]
    lettres = re.sub(r"[^A-Z]", "", nom.upper())
    if lettres.startswith(_METAUX_ENERGIE):
        return {"USD"}
    if len(lettres) >= 6:
        return {lettres[:3], lettres[3:6]}
    return set()


def decoder(contenu: bytes) -> str:
    """Texte de l'expert : UTF-16 ou UTF-8 avec marque, sinon UTF-8, sinon encodage Windows (FILE_ANSI)."""
    if contenu.startswith((b"\xff\xfe", b"\xfe\xff")):
        return contenu.decode("utf-16")
    try:
        return contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        return contenu.decode("cp1252", errors="replace")


def lire(chemin: Path) -> list[Annonce]:
    """Lit le CSV ; une ligne illisible est ignorée."""
    annonces = []
    with io.StringIO(decoder(chemin.read_bytes()), newline="") as fichier:
        for ligne in csv.DictReader(fichier, delimiter=";"):
            try:
                annonces.append(Annonce(datetime.fromtimestamp(int(ligne["utc"]), UTC),
                                        ligne["devise"].strip().upper(), int(ligne["importance"]),
                                        (ligne.get("evenement") or "").strip()[:120]))
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                continue
    return annonces


class Calendrier:
    """Relit le fichier au plus une fois par minute et répond aux questions du robot."""

    def __init__(self, dossier_commun: Callable[[], str | None], minutes: float,
                 horloge: Callable[[], float] = time.monotonic) -> None:
        self._dossier_commun = dossier_commun
        self.fenetre = timedelta(minutes=minutes)
        self._horloge = horloge
        self._lu_a: float | None = None
        self._annonces: list[Annonce] = []
        self._dossier: str | None = None
        self.etat = "absent"

    def _actualiser(self) -> None:
        maintenant = self._horloge()
        if self._lu_a is not None and maintenant - self._lu_a < 60:
            return
        self._lu_a = maintenant
        # MT5 peut être déconnecté entre deux passages : le dernier dossier connu reste valable.
        self._dossier = self._dossier_commun() or self._dossier
        chemin = Path(self._dossier) / FICHIER if self._dossier else None
        if chemin is None or not chemin.is_file():
            self._annonces, self.etat = [], "absent"
            return
        try:
            age = datetime.now(UTC) - datetime.fromtimestamp(chemin.stat().st_mtime, UTC)
            self._annonces = lire(chemin)
        except OSError:
            self._annonces, self.etat = [], "absent"
            return
        self.etat = "ancien" if age > FRAICHEUR_MAX else "ok"

    def annonce_bloquante(self, symbole: str, maintenant: datetime) -> Annonce | None:
        """Annonce à fort impact sur une devise du symbole, dans la fenêtre autour de maintenant."""
        if self.fenetre <= timedelta(0):
            return None
        self._actualiser()
        devises = devises_du_symbole(symbole)
        proches = [a for a in self._annonces if a.importance >= IMPORTANCE_FORTE and a.devise in devises
                   and abs(a.instant - maintenant) <= self.fenetre]
        return min(proches, key=lambda a: abs(a.instant - maintenant), default=None)

    def prochaines(self, maintenant: datetime, heures: float = 24) -> list[dict]:
        """Annonces fortes à venir, pour le tableau."""
        self._actualiser()
        fin = maintenant + timedelta(hours=heures)
        return [{"utc": a.instant.isoformat(), "devise": a.devise, "titre": a.titre,
                 "debut_blocage": (a.instant - self.fenetre).isoformat(),
                 "fin_blocage": (a.instant + self.fenetre).isoformat()}
                for a in sorted(self._annonces, key=lambda a: a.instant)
                if a.importance >= IMPORTANCE_FORTE and maintenant - self.fenetre <= a.instant <= fin][:12]
