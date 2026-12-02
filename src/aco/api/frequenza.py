# SPDX-License-Identifier: AGPL-3.0-or-later
"""Limiti di frequenza con contatori in SQLite (07 § 1, API-R11, R21, R29).

Finestra fissa di un minuto, ``INSERT … ON CONFLICT DO UPDATE … RETURNING`` (atomico in SQLite).
django-ratelimit non si usa finché non è verificato con le cache su database (07 § 1).
"""
import ipaddress
import time

from django.conf import settings
from django.db import connection

TENTATIVI_FALLITI = 5  # per minuto e per IP (API-R21)
BLOCCO_S = 15 * 60


def ip_client(request) -> str:
    """API-R29: X-Forwarded-For solo da un proxy fidato in elenco; l'ultimo IP non fidato della catena."""
    remoto = request.META.get("REMOTE_ADDR", "") or ""
    fidati = {x.strip() for x in settings.CONF.proxy_fidati.split(",") if x.strip()}
    if remoto in fidati and request.META.get("HTTP_X_FORWARDED_FOR"):
        catena = [x.strip() for x in request.META["HTTP_X_FORWARDED_FOR"].split(",") if x.strip()]
        for ip in reversed(catena):
            if ip not in fidati:
                return ip
    return remoto


def gruppo(ip: str) -> str:
    """IPv6 raggruppati per /64 (API-R29)."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return ip or "?"
    return str(ipaddress.ip_network(f"{a}/64", strict=False)) if a.version == 6 else str(a)


def _incrementa(chiave: str, finestra: int, peso: int) -> int:
    with connection.cursor() as c:
        c.execute("INSERT INTO contatore_frequenza(chiave, finestra, conteggio) VALUES (%s, %s, %s) "
                  "ON CONFLICT(chiave, finestra) DO UPDATE SET conteggio = conteggio + excluded.conteggio "
                  "RETURNING conteggio", [chiave, finestra, peso])
        return c.fetchone()[0]


def conta(chiave: str, limite: int, peso: int = 1) -> int:
    """0 se entro il limite, altrimenti i secondi da attendere (``Retry-After``)."""
    if limite <= 0:
        return 0
    ora = int(time.time())
    finestra = ora - ora % 60
    if _incrementa(chiave, finestra, peso) > limite:
        return max(1, finestra + 60 - ora)
    return 0


def bloccato(ip: str) -> int:
    """Secondi di blocco residui per troppi tentativi falliti (0 = libero)."""
    ora = int(time.time())
    with connection.cursor() as c:
        c.execute("SELECT max(finestra) FROM contatore_frequenza WHERE chiave = %s AND finestra > %s",
                  [f"blocco:{gruppo(ip)}", ora])
        fine = c.fetchone()[0]
    return fine - ora if fine else 0


def fallimento(ip: str) -> None:
    """Un tentativo con token non valido; oltre 5 al minuto, blocco di 15 minuti (API-R21)."""
    g = gruppo(ip)
    ora = int(time.time())
    if _incrementa(f"fallito:{g}", ora - ora % 60, 1) > TENTATIVI_FALLITI:
        _incrementa(f"blocco:{g}", ora + BLOCCO_S, 1)


def pulisci() -> int:
    """Contatori più vecchi di un'ora (i blocchi finché non scadono)."""
    with connection.cursor() as c:
        c.execute("DELETE FROM contatore_frequenza WHERE finestra < %s", [int(time.time()) - 3600])
        return c.rowcount
