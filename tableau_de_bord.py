"""Petit serveur web local qui affiche l'interface animée et l'état du robot.

Adresse : http://127.0.0.1:8765 (visible seulement depuis ce PC).
Il sert aussi de verrou : si le port est déjà pris, un autre robot tourne déjà.
"""
import json
import logging
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from secrets import compare_digest, token_urlsafe

from pilotage_local import Pilotage

log = logging.getLogger("robot")

PAGE = Path(__file__).resolve().parent / "interface" / "index.html"
INSTANTANE = "{}"   # État public publié par la tâche.
PILOTAGE: Pilotage | None = None
JETON = token_urlsafe(32)   # Protège les réglages modifiables depuis la page locale.
CHANGER_OBJECTIF: Callable[[object], float] | None = None
REGLAGES_ROBOT = None   # ReglagesRobot : période et bascule programmée, modifiables à chaud


class _Gestionnaire(BaseHTTPRequestHandler):
    def _repondre(self, code: int, contenu: bytes, type_mime: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", type_mime)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(contenu)

    def _local(self) -> bool:
        return self.headers.get("Host") in (
            f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"
        )

    def _json(self, code, data):
        self._repondre(code, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

    def do_GET(self):  # noqa: N802 (nom imposé par http.server)
        if not self._local():
            self._json(403, {"message": "Accès local uniquement."})
            return
        if self.path == "/api/pilotage" and PILOTAGE is not None:
            self._json(200, {**PILOTAGE.etat(), "jeton": PILOTAGE.jeton})
        elif self.path == "/api/reglages":
            self._json(200, {"jeton": JETON, "objectif_modifiable": CHANGER_OBJECTIF is not None,
                             "robot": REGLAGES_ROBOT.etat() if REGLAGES_ROBOT is not None else None})
        elif self.path == "/api/etat":
            self._repondre(200, INSTANTANE.encode("utf-8"), "application/json; charset=utf-8")
        elif self.path in ("/", "/index.html"):
            try:
                self._repondre(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            except OSError:
                self._repondre(500, "interface/index.html introuvable".encode(), "text/plain; charset=utf-8")
        else:
            self._repondre(404, b"", "text/plain")

    def _demande_valide(self, jeton: str) -> dict | None:
        """Corps JSON d'une page locale de même origine, avec le bon jeton ; sinon réponse d'erreur."""
        if (not self._local() or self.headers.get("Origin") != f"http://{self.headers.get('Host')}"
                or not compare_digest(self.headers.get("X-Nkap-Token", "").encode(), jeton.encode())):
            self._json(403, {"message": "Demande d’origine invalide."})
            return None
        try:
            longueur = int(self.headers.get("Content-Length", "0"))
            if not 0 < longueur <= 256:
                raise ValueError
            demande = json.loads(self.rfile.read(longueur))
            if not isinstance(demande, dict):
                raise ValueError  # noqa: TRY004 : traité comme une demande invalide (400)
        except (ValueError, UnicodeError):
            self._json(400, {"message": "Demande invalide."})
            return None
        return demande

    def do_POST(self):
        if self.path in ("/api/periode", "/api/bascule"):
            if REGLAGES_ROBOT is None:
                self._json(404, {"message": "Réglage indisponible."})
                return
            demande = self._demande_valide(JETON)
            if demande is None:
                return
            try:
                if self.path == "/api/periode":
                    periode = REGLAGES_ROBOT.changer_periode(demande.get("periode"))
                    message = f"Période {periode} : appliquée au prochain passage."
                else:
                    bascule = REGLAGES_ROBOT.changer_bascule(demande.get("bascule"))
                    message = (f"Bascule programmée chaque jour à {bascule['heure']} vers {bascule['periode']}."
                               if bascule["actif"] else "Bascule programmée désactivée.")
            except ValueError as erreur:
                self._json(400, {"message": str(erreur)})
                return
            self._json(200, {"message": message, **REGLAGES_ROBOT.etat()})
            return
        if self.path == "/api/objectif":
            if CHANGER_OBJECTIF is None:
                self._json(404, {"message": "Objectif indisponible."})
                return
            demande = self._demande_valide(JETON)
            if demande is None:
                return
            try:
                cible = CHANGER_OBJECTIF(demande.get("cible_usd"))
            except ValueError as erreur:
                self._json(400, {"message": str(erreur)})
                return
            self._json(200, {"message": f"Objectif fixé à {cible:.2f} $ dès le prochain passage.",
                             "cible_usd": cible})
            return
        if self.path != "/api/pilotage" or PILOTAGE is None:
            self._json(404, {"message": "Pilotage indisponible."})
            return
        demande = self._demande_valide(PILOTAGE.jeton)
        if demande is None:
            return
        if not isinstance(demande.get("mode"), str):
            self._json(400, {"message": "Demande invalide."})
            return
        code, message = PILOTAGE.demander(demande["mode"], confirmer_reel=demande.get("confirmer_reel") is True)
        self._json(code, {"message": message, **PILOTAGE.etat()})

    def log_message(self, *args):  # pas de bruit dans les logs
        pass


def demarrer(port: int) -> bool:
    """Lance le serveur en arrière-plan. Renvoie False si le port est déjà utilisé."""
    try:
        serveur = ThreadingHTTPServer(("127.0.0.1", port), _Gestionnaire)
    except OSError:
        return False
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    log.info("Interface disponible sur http://127.0.0.1:%s", serveur.server_port)
    return True
