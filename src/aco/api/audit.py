# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tabella ``audit`` append-only con catena di hash (07 SEC-R12..R16, 13 MCP-R25, API-R63).

Stessa costruzione della catena degli eventi (01 EVT-R01): hash = sha256(precedente || '\\n' || json canonico).
L'IP completo sta in ``audit_ip``, fuori dalla catena, e si cancella dopo 90 giorni (``conservazione``).
"""
import ipaddress
from datetime import datetime, timedelta, timezone

from django.db import transaction

from aco.core.eventi import HASH_ZERO, _iso, calcola_hash
from aco.pratiche.models import Audit, AuditIp

GIORNI_IP = 90


def tronca_ip(ip: str | None) -> str | None:
    """/24 per IPv4, /48 per IPv6 (SEC-R12)."""
    if not ip:
        return None
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return None
    return str(ipaddress.ip_network(f"{a}/{24 if a.version == 4 else 48}", strict=False))


def _campi(a: Audit) -> dict:
    return {"id": a.id, "quando": _iso(a.quando), "attore": a.attore, "canale": a.canale,
            "ip_troncato": a.ip_troncato, "azione": a.azione, "oggetto": a.oggetto, "motivo": a.motivo,
            "esito": a.esito}


def scrivi(azione: str, *, attore: str = "sistema", canale: str = "sistema", oggetto: str | None = None,
           motivo: str | None = None, esito: str = "ok", ip: str | None = None) -> Audit:
    ora = datetime.now(timezone.utc)
    with transaction.atomic():
        ultimo = Audit.objects.order_by("-id").values("id", "hash").first()
        a = Audit(id=(ultimo["id"] + 1) if ultimo else 1, quando=ora, attore=attore, canale=canale,
                  ip_troncato=tronca_ip(ip), azione=azione, oggetto=oggetto, motivo=motivo, esito=str(esito),
                  hash_precedente=ultimo["hash"] if ultimo else HASH_ZERO)
        a.hash = calcola_hash(a.hash_precedente, _campi(a))
        a.save(force_insert=True)
        if ip:
            AuditIp.objects.create(audit_id=a.id, ip=ip, scade_il=ora + timedelta(days=GIORNI_IP))
    return a


def verifica() -> list[int]:
    """SEC-R16: id delle righe non valide (vuota = catena integra)."""
    errori, prec = [], HASH_ZERO
    for a in Audit.objects.order_by("id").iterator():
        if a.hash_precedente != prec or a.hash != calcola_hash(a.hash_precedente, _campi(a)):
            errori.append(a.id)
        prec = a.hash
    return errori


def ultimo_hash() -> str:
    """SEC-R15: ancora da pubblicare ogni giorno."""
    return Audit.objects.order_by("-id").values_list("hash", flat=True).first() or HASH_ZERO


def conservazione() -> int:
    """PRIV-R11: cancella gli IP completi scaduti; la catena non cambia. Idempotente."""
    n, _ = AuditIp.objects.filter(scade_il__lt=datetime.now(timezone.utc)).delete()
    if n:
        scrivi("conservazione.audit_ip", oggetto=f"{n} righe")
    return n
