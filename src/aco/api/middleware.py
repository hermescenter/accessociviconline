# SPDX-License-Identifier: AGPL-3.0-or-later
"""Colla davanti all'API /api/v1/: limiti di frequenza, Idempotency-Key, audit (07 API-R07, R11, R21, SEC-R12)."""
import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import HttpResponse, JsonResponse

from aco.api import audit, frequenza as F
from aco.pratiche.models import Idempotenza

GIORNI_IDEMPOTENZA = 7  # 04 SCH-R53 (la 07 API-R07 diceva 24 h: prevale la 04, più recente)
PREFISSO = "/api/v1/"


def _bearer(request) -> str | None:
    h = request.META.get("HTTP_AUTHORIZATION", "")
    return h[7:].strip() or None if h.lower().startswith("bearer ") else None


def _troppe(secondi: int, motivo: str):
    r = JsonResponse({"detail": f"troppe richieste ({motivo})"}, status=429)
    r["Retry-After"] = str(secondi)
    return r


class ApiMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith(PREFISSO):
            return self.get_response(request)
        ip = F.ip_client(request)
        bearer = _bearer(request)
        if bearer and (s := F.bloccato(ip)):
            return _troppe(s, "troppi tentativi falliti")
        if bearer:
            attesa = F.conta("token:" + hashlib.sha256(bearer.encode()).hexdigest()[:24],
                             settings.CONF.limite_token_minuto)
        else:
            attesa = F.conta("ip:" + F.gruppo(ip), settings.CONF.limite_pubblico_minuto,
                             10 if request.path.endswith(".jsonl") else 1)
        if attesa:
            return _troppe(attesa, "limite al minuto")

        chiave = request.META.get("HTTP_IDEMPOTENCY_KEY")
        if chiave and bearer and request.method == "POST":
            resp = self._idempotente(request, bearer, chiave)
        else:
            resp = self.get_response(request)

        if bearer and resp.status_code == 401:
            F.fallimento(ip)
        if bearer and (request.method != "GET" or resp.status_code in (401, 403)):
            t = getattr(request, "auth", None)
            audit.scrivi(f"{request.method} {request.path[len(PREFISSO) - 1:]}", canale="api", ip=ip,
                         attore=f"token:{t.prefisso}" if hasattr(t, "prefisso") else "token:non_valido",
                         esito=str(resp.status_code))
        return resp

    def _idempotente(self, request, bearer, chiave):
        try:
            chiave = str(uuid.UUID(chiave))
        except ValueError:
            return JsonResponse({"detail": "Idempotency-Key deve essere un UUID"}, status=422)
        th = hashlib.sha256(bearer.encode()).hexdigest()
        mp = f"POST {request.path}"
        hc = hashlib.sha256((request.content_type or "").encode() + b"\n" + request.body).hexdigest()
        ora = datetime.now(timezone.utc)
        prec = Idempotenza.objects.filter(token_hash=th, chiave=chiave).first()
        if prec and prec.scade_il <= ora:
            prec.delete()  # oltre la scadenza la chiave è nuova (07 § 8)
            prec = None
        if prec:
            if prec.hash_corpo != hc or prec.metodo_percorso != mp:
                return JsonResponse({"detail": "Idempotency-Key già usata con un'altra richiesta"}, status=422)
            r = HttpResponse(bytes(prec.risposta), status=prec.stato_http, content_type=prec.tipo_contenuto)
            r["Idempotency-Replayed"] = "true"
            return r
        resp = self.get_response(request)
        if resp.status_code < 500 and resp.status_code not in (401, 429) and not resp.streaming:
            try:
                with transaction.atomic():
                    Idempotenza.objects.create(
                        chiave=chiave, token_hash=th, metodo_percorso=mp, hash_corpo=hc,
                        stato_http=resp.status_code, tipo_contenuto=resp.get("Content-Type", "application/json"),
                        risposta=resp.content, scade_il=ora + timedelta(days=GIORNI_IDEMPOTENZA))
            except IntegrityError:
                pass  # due richieste parallele con la stessa chiave: vince la prima salvata
        return resp


def pulisci_idempotenza() -> int:
    n, _ = Idempotenza.objects.filter(scade_il__lt=datetime.now(timezone.utc)).delete()
    return n


__all__ = ["ApiMiddleware", "pulisci_idempotenza"]
