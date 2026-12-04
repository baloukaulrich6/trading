"""Réglages du robot. Les secrets (mots de passe, clé API) sont lus dans le fichier .env."""
import os

from dotenv import load_dotenv

load_dotenv()


def _oui(nom, defaut="non"):
    return os.getenv(nom, defaut).strip().lower() in ("oui", "yes", "true", "1")


def _nombre(nom: str, defaut: float, minimum: float, maximum: float) -> float:
    """Réglage numérique de .env, refusé hors des bornes pour éviter une faute de frappe."""
    texte = os.getenv(nom, "").strip().replace(",", ".")
    valeur = float(texte) if texte else defaut
    if not minimum <= valeur <= maximum:
        raise ValueError(f"{nom} doit être compris entre {minimum:g} et {maximum:g}.")
    return valeur


# TEST : observation. ORDRES : exécution, soumise à la confirmation du compte réel.
MODE = os.getenv("MODE", "TEST").strip().upper()
if MODE in ("LIVE", "REEL", "RÉEL"):
    MODE = "ORDRES"
if MODE not in ("TEST", "ORDRES"):
    raise ValueError("MODE doit être TEST ou ORDRES (LIVE est un alias).")

# Délai maximal de connexion à MetaTrader 5, en millisecondes.
MT5_TIMEOUT_MS = int(os.getenv("MT5_TIMEOUT_MS", "").strip() or "60000")
if MT5_TIMEOUT_MS <= 0:
    raise ValueError("MT5_TIMEOUT_MS doit être un entier positif en millisecondes.")

# Unité de temps des bougies analysées : M30 par défaut. Modifiable à chaud depuis le tableau.
DUREES_PERIODE = {"M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}
PERIODE = os.getenv("NKAP_PERIODE", "M30").strip().upper() or "M30"
if PERIODE not in DUREES_PERIODE:
    raise ValueError("NKAP_PERIODE doit valoir " + ", ".join(DUREES_PERIODE) + ".")

# Marchés suivis (noms de base, le suffixe du courtier est trouvé automatiquement)
SYMBOLES = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD"]

# Gestion du risque
# Risque par trade et risque total, en % du capital (.env : NKAP_RISQUE_PCT, NKAP_RISQUE_TOTAL_PCT).
# 1,5 % et 4 % par défaut. Plafonds absolus : 10 % par trade et 20 % au total (accord écrit du 01/12/2026).
RISQUE_PAR_TRADE = _nombre("NKAP_RISQUE_PCT", 1.5, 0.1, 10.0) / 100
RISQUE_TOTAL = _nombre("NKAP_RISQUE_TOTAL_PCT", 4.0, 0.1, 20.0) / 100
if RISQUE_TOTAL < RISQUE_PAR_TRADE:
    raise ValueError("NKAP_RISQUE_TOTAL_PCT doit être au moins égal à NKAP_RISQUE_PCT.")
MAX_POSITIONS = 4            # positions ouvertes au maximum par courtier
SEUIL_ARRET = 0.80           # arrêt des nouveaux trades si le capital tombe sous 80 % du départ

# Module Turtles (canaux de Donchian)
TURTLES_ENTREE = int(_nombre("NKAP_CASSURE_BOUGIES", 10, 5, 60))  # cassure des N dernières bougies
TURTLES_SORTIE = max(2, TURTLES_ENTREE // 2)                       # sortie sur le canal de N/2 bougies
ATR_PERIODE = 20             # N = ATR sur 20 jours
# Une seule position du robot par devise et par sens (« dollar en hausse », « euro en baisse »…).
EXPOSITION_MAX = int(_nombre("NKAP_EXPOSITION_MAX", 1, 1, 4))
# Protection de la journée (heure de Douala) : plus de nouvelle entrée après une perte de
# NKAP_PERTE_JOUR_PCT % du capital de début de journée, ou quand la journée a rendu
# NKAP_GAINS_RENDUS_PCT % de son meilleur gain (protégé dès NKAP_GAIN_PROTEGE_PCT %). 0 désactive.
PERTE_JOUR = _nombre("NKAP_PERTE_JOUR_PCT", 3, 0, 50) / 100
GAINS_RENDUS = _nombre("NKAP_GAINS_RENDUS_PCT", 50, 0, 100) / 100
# La protection des gains rendus n'agit qu'après ce nombre de trades fermés dans la journée.
TRADES_MIN_JOUR = int(_nombre("NKAP_TRADES_MIN_JOUR", 5, 0, 50))
# Gain visé au plus par trade, en dollars : l'objectif (TP) est rapproché au-delà. 0 désactive.
GAIN_MAX_USD = _nombre("NKAP_GAIN_MAX_USD", 5, 0, 1_000_000)
GAIN_MIN_PROTEGE = _nombre("NKAP_GAIN_PROTEGE_PCT", 2, 0, 100) / 100
# Pas de nouvelle entrée N minutes avant et après une annonce forte (0 désactive le filtre).
ANNONCES_MINUTES = _nombre("NKAP_ANNONCES_MINUTES", 30, 0, 240)
STOP_EN_N = _nombre("NKAP_STOP_ATR", 2.0, 0.5, 4.0)  # stop à 2N par défaut (NKAP_STOP_ATR)

# Détecteur de régime (Even Better Sinewave d'Ehlers)
EBSW_DUREE = 40
EBSW_LISSAGE = 10
SEUIL_TENDANCE = 0.85        # |EBSW| >= 0,85 : tendance, sinon : cycle

# Module contrarien (mode cycle uniquement)
RSI_PERIODE = 2
RSI_ACHAT = 10
RSI_VENTE = 90
SMA_LONGUE = 200
SMA_SORTIE = 5

# Identifiant des ordres du robot dans MT5
MAGIC = 20261121

# Courtiers : un terminal MT5 installé dans un dossier séparé pour chacun
COURTIERS = [
    {
        "nom": "EXNESS",
        "actif": _oui("EXNESS_ACTIF", "oui"),
        "login": int(os.getenv("EXNESS_LOGIN", "0") or 0),
        "mot_de_passe": os.getenv("EXNESS_MOT_DE_PASSE", ""),
        "serveur": os.getenv("EXNESS_SERVEUR", ""),
        "chemin": os.getenv("EXNESS_CHEMIN", ""),
    },
    {
        "nom": "HFM",
        "actif": _oui("HFM_ACTIF", "non"),
        "login": int(os.getenv("HFM_LOGIN", "0") or 0),
        "mot_de_passe": os.getenv("HFM_MOT_DE_PASSE", ""),
        "serveur": os.getenv("HFM_SERVEUR", ""),
        "chemin": os.getenv("HFM_CHEMIN", ""),
    },
]

# Claude : simple droit de veto, jamais de décision d'achat ou de vente
CLAUDE_ACTIF = _oui("CLAUDE_ACTIF", "oui")
CLAUDE_MODELE = os.getenv("CLAUDE_MODELE", "claude-haiku-5-5")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# Fichiers produits par le robot
FICHIER_ETAT = "etat.json"
FICHIER_JOURNAL = "journal.csv"
FICHIER_LOG = "robot.log"
