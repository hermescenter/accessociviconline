# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finestra di invio (02 PEC-R20, LIM-07): una sola funzione per scheduler e trasporto.

Lun-ven 9-12 ora italiana, esclusi festivi nazionali (``holidays``), giorni prima dei
festivi e il periodo 5-25 agosto.
"""
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import holidays

ROMA = ZoneInfo("Europe/Rome")
APERTURA, CHIUSURA = time(9), time(12)


@lru_cache(maxsize=8)
def _festivi(anno: int):
    return holidays.Italy(years=[anno, anno + 1])


def giorno_utile(g: date) -> bool:
    if g.weekday() >= 5 or g in _festivi(g.year):
        return False
    if g.month == 8 and 5 <= g.day <= 25:
        return False
    domani = g + timedelta(days=1)
    return domani not in _festivi(domani.year)  # prefestivo


def in_finestra(dt: datetime) -> bool:
    locale = dt.astimezone(ROMA)
    return giorno_utile(locale.date()) and APERTURA <= locale.time() < CHIUSURA


def prossima_apertura(dt: datetime) -> datetime:
    """Primo istante >= dt dentro la finestra."""
    if in_finestra(dt):
        return dt
    locale = dt.astimezone(ROMA)
    g = locale.date()
    if locale.time() >= APERTURA:
        g += timedelta(days=1)
    while not giorno_utile(g):
        g += timedelta(days=1)
    return datetime.combine(g, APERTURA, tzinfo=ROMA)


def giorno_roma(dt: datetime) -> date:
    return dt.astimezone(ROMA).date()
