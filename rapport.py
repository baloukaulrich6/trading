"""Bilans du robot à partir des transactions enregistrées par MT5."""
from datetime import timedelta, timezone

DOUALA = timezone(timedelta(hours=1), "Douala")


def debut_jour(maintenant):
    return maintenant.astimezone(DOUALA).replace(hour=0, minute=0, second=0, microsecond=0)


def debut_semaine(maintenant):
    jour = debut_jour(maintenant)
    return jour - timedelta(days=jour.weekday())


def montant_transaction(deal):
    return deal.profit + deal.commission + deal.swap + deal.fee


def trades_clotures(transactions, magic, limite=200):
    """Trades fermés du robot, regroupés par position : sens, prix d'entrée et de sortie, net."""
    par_position = {}
    for deal in transactions or ():
        par_position.setdefault(getattr(deal, "position_id", 0) or deal.ticket, []).append(deal)
    trades = []
    for deals in par_position.values():
        if not any(d.magic == magic for d in deals):
            continue
        entrees = [d for d in deals if getattr(d, "entry", -1) == 0]
        sorties = [d for d in deals if getattr(d, "entry", -1) in (1, 2, 3)]
        if not sorties:
            continue
        entree, sortie = (entrees[0] if entrees else None), sorties[-1]
        achat = entree.type == 0 if entree is not None else sortie.type == 1
        trades.append({
            "symbole": sortie.symbol, "sens": "achat" if achat else "vente",
            "volume": getattr(entree or sortie, "volume", 0.0),
            "prix_entree": getattr(entree, "price", None), "prix_sortie": getattr(sortie, "price", None),
            "ouverture": getattr(entree, "time", None), "fermeture": sortie.time,
            "net": sum(montant_transaction(d) for d in deals),
        })
    return sorted(trades, key=lambda t: t["fermeture"])[-limite:]


def bilan(transactions, magic):
    if transactions is None:
        return None, None
    montants = [montant_transaction(deal) for deal in transactions if deal.magic == magic]
    return sum(montants), len(montants)
