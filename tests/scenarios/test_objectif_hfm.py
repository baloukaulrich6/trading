import sys
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from objectif_hfm import Objectif, SuiviObjectif


def test_objectif_en_usc_et_persistant(tmp_path):
    fichier = tmp_path / "automatique.db"
    objectif = Objectif(10, date(2026, 11, 27))
    instant = datetime(2026, 11, 27, 22, 59, tzinfo=UTC)
    suivi = SuiviObjectif(fichier, objectif)
    en_cours = suivi.observer("hfm:1", 501, "USC", instant)
    assert en_cours["solde_usd"] == pytest.approx(5.01)
    assert not en_cours["bloque"]
    assert suivi.observer("hfm:1", 1001, "USC", instant)["bloque"]
    assert SuiviObjectif(fichier, objectif).observer("hfm:1", 990, "USC", instant)["bloque"]
    assert not suivi.observer("hfm:2", 990, "USC", instant)["bloque"]


def test_echeance_douala_et_devise_inconnue(tmp_path):
    suivi = SuiviObjectif(tmp_path / "automatique.db", Objectif(10, date(2026, 11, 27)))
    instant = datetime(2026, 11, 27, 22, 59, tzinfo=UTC)
    assert suivi.observer("hfm:1", 8, "EUR", instant)["bloque"]
    expire = suivi.observer("hfm:1", 8, "USD", instant.replace(hour=23, minute=0))
    assert "Échéance" in expire["motif"] and expire["bloque"]


def test_objectif_par_defaut_sans_echeance_et_reglable(tmp_path, monkeypatch):
    monkeypatch.delenv("NKAP_OBJECTIF_USD", raising=False)
    monkeypatch.delenv("NKAP_OBJECTIF_DATE_FIN", raising=False)
    objectif = Objectif.configurer()
    assert objectif == Objectif(60.0, None)
    monkeypatch.setenv("NKAP_OBJECTIF_USD", "non")
    assert Objectif.configurer() is None

    fichier = tmp_path / "automatique.db"
    suivi = SuiviObjectif(fichier, objectif)
    instant = datetime(2030, 1, 1, tzinfo=UTC)
    en_cours = suivi.observer("hfm:1", 2022, "USC", instant)
    assert not en_cours["bloque"] and en_cours["solde_usd"] == pytest.approx(20.22)
    assert suivi.observer("hfm:1", 6000, "USC", instant)["atteint"], "60 $ atteints"

    assert suivi.changer_cible(90) == 90.0
    assert not suivi.observer("hfm:1", 6000, "USC", instant)["bloque"], "cible relevée : reprise"
    assert SuiviObjectif(fichier, objectif).objectif.cible_usd == 90.0, "réglage conservé"
    for invalide in ("90", True, -5, 0, float("nan")):
        with pytest.raises(ValueError):
            suivi.changer_cible(invalide)
