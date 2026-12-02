# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finestra di invio (02 PEC-R20, 04 LIM-07): una sola funzione per scheduler e trasporto.

Giorni: lun-ven, esclusi festivi nazionali (``holidays``), giorni prima dei festivi e il periodo 5-25 agosto.
Ore: dal 2/12/2026 (decisione di Fabio, D-27) **tutto il giorno** (0-24, ora italiana) come default dell'istanza;
una campagna può restringerle con il limite ``finestra_oraria`` (es. ``[9, 12]``, 04 CAM-R05). Una finestra è una
coppia ``(inizio, fine)`` di ore intere con 0 ≤ inizio < fine ≤ 24.
"""
import math
import random
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

import holidays

ROMA = ZoneInfo("Europe/Rome")
FINESTRA_ISTANZA = (0, 24)  # LIM-07 dal 2/12/2026 (era 9-12)
MINUTI_FRA_GIRI = 5  # SCH-R02.5: un giro dello scheduler ogni 5 minuti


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


def normalizza(finestra) -> tuple[int, int]:
    """``None`` → finestra dell'istanza; altrimenti (inizio, fine) validata."""
    if finestra is None:
        return FINESTRA_ISTANZA
    inizio, fine = (int(x) for x in finestra)
    if not 0 <= inizio < fine <= 24:
        raise ValueError(f"finestra oraria non valida: {finestra!r} (serve 0 ≤ inizio < fine ≤ 24)")
    return inizio, fine


def ore(finestra=None) -> int:
    inizio, fine = normalizza(finestra)
    return fine - inizio


def _limiti(g: date, finestra) -> tuple[datetime, datetime]:
    inizio, fine = normalizza(finestra)
    a = datetime.combine(g, time(inizio), tzinfo=ROMA)
    b = datetime.combine(g + timedelta(days=1), time(0), tzinfo=ROMA) if fine == 24 else \
        datetime.combine(g, time(fine), tzinfo=ROMA)
    return a, b


def in_finestra(dt: datetime, finestra=None) -> bool:
    locale = dt.astimezone(ROMA)
    if not giorno_utile(locale.date()):
        return False
    a, b = _limiti(locale.date(), finestra)
    return a <= locale < b


def prossima_apertura(dt: datetime, finestra=None) -> datetime:
    """Primo istante >= dt dentro la finestra."""
    if in_finestra(dt, finestra):
        return dt
    locale = dt.astimezone(ROMA)
    g = locale.date()
    if locale >= _limiti(g, finestra)[0]:
        g += timedelta(days=1)
    while not giorno_utile(g):
        g += timedelta(days=1)
    return _limiti(g, finestra)[0]


def giri_rimanenti(dt: datetime, finestra=None) -> int:
    """Giri dello scheduler (uno ogni 5 minuti) da ``dt`` alla chiusura della finestra di oggi, almeno 1."""
    locale = dt.astimezone(ROMA)
    fine = _limiti(locale.date(), finestra)[1]
    return max(1, math.ceil((fine - locale).total_seconds() / 60 / MINUTI_FRA_GIRI))


def quota_giro(residuo: int, dt: datetime, finestra=None, rng=random) -> int:
    """SCH-R02.5 (D-27): distribuzione uniforme nella finestra con variazione casuale. Il residuo di oggi si divide
    per i giri rimanenti; la parte frazionaria diventa un invio in più con quella probabilità, così in media il
    ritmo è uniforme e gli istanti non sono regolari."""
    if residuo <= 0:
        return 0
    q = residuo / giri_rimanenti(dt, finestra)
    intera = math.floor(q)
    return min(residuo, intera + (1 if rng.random() < q - intera else 0))


def giorno_roma(dt: datetime) -> date:
    return dt.astimezone(ROMA).date()
