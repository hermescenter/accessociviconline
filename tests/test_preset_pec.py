# SPDX-License-Identifier: AGPL-3.0-or-later
"""02 PEC-R05b e PEC-R05c (0.11): default della casella e preset dei gestori come soli dati (#6)."""
from pathlib import Path

import pytest
import yaml

PRESET = Path(__file__).resolve().parent.parent / "config" / "preset-pec.yaml"
LIMITI = ("max_per_minuto", "max_per_ora", "max_per_giorno")


def test_preset_hanno_fonte_e_valori_validi():
    d = yaml.safe_load(PRESET.read_text(encoding="utf-8"))
    assert d["formato"] == "aco.preset-pec/1"
    assert {k: d["predefinito_istanza"][k] for k in LIMITI} == {"max_per_minuto": 5, "max_per_ora": 60, "max_per_giorno": 150}
    ids = [p["id"] for p in d["preset"]]
    assert len(ids) == len(set(ids))
    for p in d["preset"]:
        assert p["fonti"] and all(u.startswith("https://") for u in p["fonti"]), p["id"]
        assert p["livello"] in ("V", "R")
        prop, gest = p["proposta"], p["limiti_gestore"]
        assert prop["max_per_giorno"] > 0
        for k in LIMITI:  # la proposta non supera mai il limite pubblicato dal gestore
            if gest.get(k) and prop.get(k):
                assert prop[k] <= gest[k], (p["id"], k)


@pytest.mark.django_db
def test_default_casella():
    from aco.pratiche.models import CasellaPec

    c = CasellaPec()
    assert (c.max_per_minuto, c.max_per_ora, c.max_per_giorno) == (5, 60, 150)
