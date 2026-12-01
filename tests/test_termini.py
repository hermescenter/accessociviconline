# SPDX-License-Identifier: AGPL-3.0-or-later
"""03 § 6: calendario dei termini (CA-01, CA-13), sospensione (WF-R24, CA-08), sollecito anticipato."""
from datetime import date, datetime, timezone

import pytest

from aco.pratiche import termini

# 03 § 6.3, riga per riga (CA-01)
ESEMPI = [
    (datetime(2026, 3, 2, 9, 14, tzinfo=timezone.utc), 30, date(2026, 4, 1)),     # ordinario
    (date(2026, 3, 6), 30, date(2026, 4, 7)),                                     # Pasqua e Pasquetta
    (date(2026, 3, 5), 30, date(2026, 4, 4)),                                     # sabato non sposta
    (datetime(2026, 1, 31, 22, 59, tzinfo=timezone.utc), 30, date(2026, 3, 2)),   # 23:59 a Roma
    (date(2026, 5, 5), 20, date(2026, 5, 25)),                                    # riesame
    (date(2026, 5, 5), 30, date(2026, 6, 4)),                                     # riesame col Garante
    (date(2026, 12, 1), 30, date(2026, 12, 31)),                                  # fine anno
    (date(2026, 11, 25), 30, date(2026, 12, 28)),                                 # Natale, S. Stefano, domenica
]


@pytest.mark.parametrize("inizio,giorni,atteso", ESEMPI)
def test_ca01_esempi_della_spec(inizio, giorni, atteso):
    assert termini.scadenza(inizio, giorni, sabato=False) == atteso


def test_giorno_iniziale_in_ora_di_roma():
    # 31/1 23:30 UTC = 1/2 00:30 a Roma: il giorno è l'1/2 (caso limite 9)
    assert termini.giorno(datetime(2026, 1, 31, 23, 30, tzinfo=timezone.utc)) == date(2026, 2, 1)


def test_ca13_quattro_ottobre():
    assert termini.festivo_ente(date(2027, 10, 4), sabato=False)  # lunedì 2027
    assert termini.scadenza(date(2027, 9, 4), 30, sabato=False) == date(2027, 10, 5)


def test_sabato_festivo_configurabile():
    assert termini.scadenza(date(2026, 3, 5), 30, sabato=True) == date(2026, 4, 7)  # sab, dom Pasqua, Pasquetta


def test_ca08_sospensione_controinteressati_stimata():
    nuova, giorni, stima = termini.con_sospensione(date(2026, 4, 1), date(2026, 3, 10), None)
    assert (nuova, giorni, stima) == (date(2026, 4, 16), 15, True)
    nuova, giorni, stima = termini.con_sospensione(date(2026, 4, 1), date(2026, 3, 10), date(2026, 3, 18))
    assert (nuova, giorni, stima) == (date(2026, 4, 9), 8, False)


def test_sollecito_anticipato_al_feriale():
    assert termini.anticipa_feriale(date(2026, 3, 29)) == date(2026, 3, 27)  # domenica -> venerdì
    assert termini.anticipa_feriale(date(2026, 4, 6)) == date(2026, 4, 3)   # Pasquetta -> venerdì


def test_tar_non_slitta():
    """WF-R23: per i nostri termini la data più prudente, senza slittamenti."""
    assert termini.scadenza(date(2026, 3, 6), 30, sposta=False) == date(2026, 4, 5)
