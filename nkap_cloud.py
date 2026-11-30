"""Lance Nkap sans terminal MetaTrader 5 local, en passant par l'API cloud MetaApi.

Prérequis dans `.env` : METAAPI_JETON, METAAPI_COMPTE_ID, ainsi que HFM_LOGIN et
HFM_SERVEUR identiques au compte enregistré chez MetaApi. Le mot de passe MT5 reste
chez MetaApi : HFM_MOT_DE_PASSE n'est pas utilisé ici.

    python nkap_cloud.py            # surveillance continue, comme la tâche Windows
    python nkap_cloud.py --une-fois # un seul passage, comme robot.py
"""
import argparse
import os

from dotenv import load_dotenv


def main(arguments: list[str] | None = None) -> None:
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parseur.add_argument("--une-fois", action="store_true", help="un seul passage puis arrêt")
    options = parseur.parse_args(arguments)
    load_dotenv()

    import metaapi_mt5

    jeton = os.getenv("METAAPI_JETON", "").strip()
    compte = os.getenv("METAAPI_COMPTE_ID", "").strip()
    if not jeton or not compte:
        raise SystemExit("Renseigne METAAPI_JETON et METAAPI_COMPTE_ID dans .env.")
    metaapi_mt5.installer(metaapi_mt5.PasserelleMetaApi(jeton, compte))

    if options.une_fois:
        import robot

        robot.main()
    else:
        import automatique

        automatique.main()


if __name__ == "__main__":
    main()
