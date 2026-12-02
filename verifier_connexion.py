"""Diagnostic : vérifie la connexion à chaque courtier actif et ce que le robot pourra trader.

À lancer AVANT le robot : python verifier_connexion.py
Aucun ordre n'est envoyé.
"""
import config as C
import strategie as S
from courtier import Courtier, distance_stop_minimale, placer_stop
from univers_marches import marches


def verifier(conf: dict) -> None:
    print(f"\n===== {conf['nom']} =====")
    c = Courtier(conf)
    c.connecter()
    try:
        compte = c.infos_compte()
        print(f"Compte {compte.login} | serveur {c.serveur} | "
              f"{'RÉEL' if c.est_compte_reel() else 'démo'}")
        print(f"Capital {compte.equity:.2f} {compte.currency} | levier 1:{compte.leverage}")
        print(f"Marge libre {compte.margin_free:.2f} {compte.currency} | "
              f"Budget au stop {compte.equity * C.RISQUE_PAR_TRADE:.2f} {compte.currency} "
              f"({C.RISQUE_PAR_TRADE:.1%} par trade, {C.RISQUE_TOTAL:.0%} au total)")
        print(f"Bougies {C.PERIODE} | stop à {C.STOP_EN_N:g} ATR")

        for base in marches(c.nom):
            symbole = c.trouver_symbole(base)
            if symbole is None:
                print(f"- {base} : introuvable chez ce courtier")
                continue
            info = c.info_symbole(symbole)
            ligne = S.preparer(c.bougies(symbole, 400)).iloc[-1]
            distance = C.STOP_EN_N * ligne["atr"]
            signal = S.signal_entree(ligne)
            print(f"- {symbole} | lot minimal {info.volume_min} | "
                  f"signal : {signal['sens'] if signal else 'aucun'} | stop {distance:.{info.digits}f} "
                  f"(écart minimal courtier {distance_stop_minimale(info):.{info.digits}f})")
            for sens in ("achat", "vente"):
                try:
                    prix = c.prix_actuel(symbole, sens)
                    stop = placer_stop(prix, distance, sens == "achat", info)
                    risque, marge = c.cout_ordre(symbole, sens, info.volume_min, prix, stop)
                    limites = []
                    if risque > compte.equity * C.RISQUE_PAR_TRADE:
                        limites.append("risque trop élevé")
                    if marge > compte.margin_free:
                        limites.append("marge insuffisante")
                    resultat = ", ".join(limites) or "lot minimal compatible"
                    part = risque / compte.equity * 100 if compte.equity > 0 else float("inf")
                    print(f"  {sens} : risque {risque:.2f} {compte.currency} ({part:.1f} % du capital) | "
                          f"marge {marge:.2f} {compte.currency} | {resultat}")
                except ValueError as erreur:
                    print(f"  {sens} : {erreur}")
    finally:
        c.deconnecter()


if __name__ == "__main__":
    actifs = [conf for conf in C.COURTIERS if conf["actif"]]
    if not actifs:
        print("Aucun courtier actif : vérifie EXNESS_ACTIF / HFM_ACTIF dans .env")
    for conf in actifs:
        try:
            verifier(conf)
        except Exception as erreur:
            print(f"{conf['nom']} : ERREUR -> {erreur}")
