# SPDX-License-Identifier: AGPL-3.0-or-later
"""Token API (07 § 5.1): formato aco_<ambiente>_<prefisso8>_<segreto>, nel database solo lo sha256."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.db import transaction

from aco.core import eventi
from aco.pratiche.models import ApiToken

MAX_GIORNI = 365  # API-R18
AMBITI = ("api", "mcp")  # 13 MCP-R13: un token può valere solo per l'API REST o solo per MCP; predefinito entrambi


def _hash(t: str) -> str:
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def crea(utente, nome: str, *, giorni: int = 90, ambiti=AMBITI) -> str:
    """Restituisce il token in chiaro **una volta**; si salvano hash, prefisso e scadenza (API-R16..R18)."""
    if not 1 <= giorni <= MAX_GIORNI:
        raise ValueError(f"scadenza fra 1 e {MAX_GIORNI} giorni")
    ambiti = sorted(set(ambiti or ()))
    if not ambiti or set(ambiti) - set(AMBITI):
        raise ValueError(f"ambiti ammessi: {', '.join(AMBITI)} (almeno uno)")
    ambiente = "live" if settings.CONF.modalita == "server" else "loc"
    ora = datetime.now(timezone.utc)
    with transaction.atomic():
        while True:
            prefisso = secrets.token_urlsafe(6)[:8].replace("_", "x").replace("-", "y")
            if not ApiToken.objects.filter(prefisso=prefisso).exists():
                break
        chiaro = f"aco_{ambiente}_{prefisso}_{secrets.token_urlsafe(32)}"
        t = ApiToken.objects.create(utente=utente, nome=nome, prefisso=prefisso, hash=_hash(chiaro),
                                    ambiti=list(ambiti), creato_il=ora, scade_il=ora + timedelta(days=giorni))
        eventi.scrivi("api.token_creato", attore=f"utente:{utente.id}", utente=utente,
                      dati={"token_id": t.id, "prefisso": prefisso, "nome": nome, "scade_il": t.scade_il.isoformat(),
                            "ambiti": ambiti})
    return chiaro


def verifica(chiaro: str) -> ApiToken | None:
    """Token valido (non revocato, non scaduto) o None; confronto in tempo costante (API-R20)."""
    parti = (chiaro or "").split("_")
    if len(parti) < 4 or parti[0] != "aco":
        return None
    t = ApiToken.objects.select_related("utente").filter(prefisso=parti[2]).first()
    if t is None or not hmac.compare_digest(t.hash, _hash(chiaro)):
        return None
    ora = datetime.now(timezone.utc)
    if t.revocato_il or (t.scade_il and t.scade_il < ora) or not t.utente.attivo:
        return None
    ApiToken.objects.filter(id=t.id).update(ultimo_uso_il=ora)
    return t


def ha_ambito(t: ApiToken, ambito: str) -> bool:
    """MCP-R13: ``api`` per /api/v1/, ``mcp`` per /mcp."""
    return ambito in (t.ambiti or [])


def revoca(t: ApiToken, motivo: str, *, attore: str = "sistema"):
    with transaction.atomic():
        ApiToken.objects.filter(id=t.id, revocato_il__isnull=True).update(revocato_il=datetime.now(timezone.utc))
        eventi.scrivi("api.token_revocato", attore=attore, dati={"token_id": t.id, "prefisso": t.prefisso,
                                                                  "motivo": motivo})


def revoca_se_esposto(chiaro: str) -> bool:
    """API-R19: un token finito nella query string è compromesso e si revoca."""
    parti = (chiaro or "").split("_")
    t = ApiToken.objects.filter(prefisso=parti[2]).first() if len(parti) >= 4 else None
    if t and hmac.compare_digest(t.hash, _hash(chiaro)):
        revoca(t, "token nella query string (API-R19)")
        return True
    return False
