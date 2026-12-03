# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finestra di invio (02 PEC-R20, 04 LIM-07): una sola funzione per scheduler e trasporto.

Giorni (04 LIM-08): dal 3/12/2026 (decisione di Fabio, D-29) **tutti i giorni**, sabato e domenica compresi. Le
esclusioni di calendario della politica precedente (sabato e domenica, festivi nazionali di ``holidays``, giorni prima dei
festivi, 5-25 agosto) restano **opzioni dell'istanza**, spente di default (``invio_escludi_*`` della configurazione).
Il software non esclude giorni per ragioni tecniche: il gestore PEC accetta e consegna anche nei festivi.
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
MARGINE_RITMO = 1.2  # SCH-R02.6: un giro può superare il ritmo costante al massimo del 20 % (variazione casuale)


ESCLUSIONI = ("weekend", "festivi", "prefestivi", "agosto")  # opzioni di LIM-08 (D-29: tutte spente di default)


@lru_cache(maxsize=8)
def _festivi(anno: int):
    return holidays.Italy(years=[anno, anno + 1])


def esclusioni_istanza() -> frozenset:
    """Esclusioni di calendario accese nella configurazione dell'istanza (``invio_escludi_<nome>``); nessuna di
    default. Senza Django configurato (script e test puri) nessuna."""
    try:
        from django.conf import settings
        conf = settings.CONF
    except Exception:  # noqa: BLE001 - Django non configurato
        return frozenset()
    return frozenset(e for e in ESCLUSIONI if getattr(conf, f"invio_escludi_{e}", False))


def giorno_utile(g: date, esclusioni=None) -> bool:
    """LIM-08: True se si può inviare nel giorno ``g``. ``esclusioni``: sottoinsieme di ``ESCLUSIONI``
    (None = quelle dell'istanza, di default nessuna: 7 giorni su 7)."""
    ex = esclusioni_istanza() if esclusioni is None else frozenset(esclusioni)
    if not ex:
        return True
    if "weekend" in ex and g.weekday() >= 5:
        return False
    if "festivi" in ex and g in _festivi(g.year):
        return False
    if "agosto" in ex and g.month == 8 and 5 <= g.day <= 25:
        return False
    domani = g + timedelta(days=1)
    return not ("prefestivi" in ex and domani in _festivi(domani.year))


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


def in_finestra(dt: datetime, finestra=None, esclusioni=None) -> bool:
    locale = dt.astimezone(ROMA)
    if not giorno_utile(locale.date(), esclusioni):
        return False
    a, b = _limiti(locale.date(), finestra)
    return a <= locale < b


def prossima_apertura(dt: datetime, finestra=None, esclusioni=None) -> datetime:
    """Primo istante >= dt dentro la finestra."""
    if in_finestra(dt, finestra, esclusioni):
        return dt
    locale = dt.astimezone(ROMA)
    g = locale.date()
    if locale >= _limiti(g, finestra)[0]:
        g += timedelta(days=1)
    while not giorno_utile(g, esclusioni):
        g += timedelta(days=1)
    return _limiti(g, finestra)[0]


def giri_rimanenti(dt: datetime, finestra=None) -> int:
    """Giri dello scheduler (uno ogni 5 minuti) da ``dt`` alla chiusura della finestra di oggi, almeno 1."""
    locale = dt.astimezone(ROMA)
    fine = _limiti(locale.date(), finestra)[1]
    return max(1, math.ceil((fine - locale).total_seconds() / 60 / MINUTI_FRA_GIRI))


def giri_finestra(finestra=None) -> int:
    """Giri dello scheduler in una finestra intera (288 in 24 ore)."""
    return ore(finestra) * 60 // MINUTI_FRA_GIRI


def quota_giro(residuo: int, dt: datetime, finestra=None, rng=random, tetto: int | None = None) -> int:
    """SCH-R02.5 (D-27) e SCH-R02.6 (ritmo costante, D-29): distribuzione uniforme nella finestra con variazione
    casuale. Il residuo di oggi si divide per i giri rimanenti; la parte frazionaria diventa un invio in più con
    quella probabilità, così in media il ritmo è uniforme e gli istanti non sono regolari.

    ``tetto`` (invii del giorno intero): la quota non supera mai il ritmo costante ``tetto / giri della finestra``
    più il ``MARGINE_RITMO`` (20 %), così un avvio a metà giornata, una pausa della casella o un giro saltato non
    diventano una raffica di recupero; il margine assorbe la variazione casuale e tiene il giorno «provato»
    (con 50 al giorno, simulazione di 500 giorni: media 48,9 invii, sotto l'80 % in 1 giorno su 500; senza margine 22).
    La taratura (02 PEC-R05d) misura così i limiti a ritmo costante: con 50 al giorno su 24 ore un invio ogni
    28,8 minuti in media. Senza ``tetto`` (chiamate dirette) vale il solo residuo e l'ultimo giro invia il resto."""
    if residuo <= 0:
        return 0
    q = residuo / giri_rimanenti(dt, finestra)
    if tetto is not None:
        q = min(q, MARGINE_RITMO * tetto / giri_finestra(finestra))
    intera = math.floor(q)
    return min(residuo, intera + (1 if rng.random() < q - intera else 0))


def giorno_roma(dt: datetime) -> date:
    return dt.astimezone(ROMA).date()
