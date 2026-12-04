import os
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
CLES = ("NKAP_RISQUE_PCT", "NKAP_RISQUE_TOTAL_PCT", "NKAP_STOP_ATR", "NKAP_PERIODE")


def _lire(tmp_path, **reglages):
    env = {k: v for k, v in os.environ.items() if k not in CLES}
    env.update(reglages)
    code = "import config as C; print(C.RISQUE_PAR_TRADE, C.RISQUE_TOTAL, C.STOP_EN_N, C.PERIODE)"
    sortie = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(RACINE)!r}); {code}"],
                            check=False, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    return sortie.returncode, sortie.stdout.split(), sortie.stderr


def test_reglages_par_defaut(tmp_path):
    code, valeurs, _ = _lire(tmp_path)
    assert code == 0 and [float(v) for v in valeurs[:3]] == [0.015, 0.04, 2.0] and valeurs[3] == "M30"


def test_reglage_petit_compte(tmp_path):
    code, valeurs, _ = _lire(tmp_path, NKAP_RISQUE_PCT="6", NKAP_RISQUE_TOTAL_PCT="12",
                             NKAP_STOP_ATR="1", NKAP_PERIODE="H1")
    assert code == 0 and [float(v) for v in valeurs[:3]] == pytest.approx([0.06, 0.12, 1.0])


@pytest.mark.parametrize("reglages", [
    {"NKAP_RISQUE_PCT": "25"},
    {"NKAP_RISQUE_TOTAL_PCT": "30"},
    {"NKAP_RISQUE_PCT": "6", "NKAP_RISQUE_TOTAL_PCT": "4"},
    {"NKAP_STOP_ATR": "0.1"},
])
def test_reglages_hors_bornes_refuses(tmp_path, reglages):
    code, _, erreur = _lire(tmp_path, **reglages)
    assert code != 0 and "ValueError" in erreur
