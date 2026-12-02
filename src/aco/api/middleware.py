# SPDX-License-Identifier: AGPL-3.0-or-later
"""Colla davanti all'API /api/v1/: limiti di frequenza, Idempotency-Key, audit (07 API-R07, R11, R21, SEC-R12)."""
import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import HttpResponse, JsonResponse
from django.utils.cache import get_conditional_response, set_response_etag

from aco.api import audit, frequenza as F
from aco.pratiche.models import Idempotenza

GIORNI_IDEMPOTENZA = 7  # 04 SCH-R53 (la 07 API-R07 diceva 24 h: prevale la 04, più recente)
PREFISSO = "/api/v1/"
IN_CORSO = 0  # stato_http della chiave prenotata e non ancora completata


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
        # credenziale anche in query (API-R19): l'IP bloccato non passa né di qui né col Bearer (API-R21)
        credenziale = bearer or any(request.GET.get(k) for k in ("token", "access_token", "api_key"))
        pubblica = request.path.startswith(PREFISSO + "pub/")
        if credenziale and (s := F.bloccato(ip)):
            return self._audit(request, ip, _troppe(s, "troppi tentativi falliti"), True)
        # sulle rotte pubbliche un token non dà 401: si conta sempre l'IP, altrimenti un token
        # inventato a ogni richiesta darebbe un contatore nuovo (API-R11)
        if pubblica or not bearer:
            attesa = F.conta("ip:" + F.gruppo(ip), settings.CONF.limite_pubblico_minuto,
                             10 if request.path.endswith(".jsonl") else 1)
        else:  # rotte private: un token non valido dà 401 e conta come tentativo fallito
            attesa = F.conta("token:" + hashlib.sha256(bearer.encode()).hexdigest()[:24],
                             settings.CONF.limite_token_minuto)
        if attesa:
            return self._audit(request, ip, _troppe(attesa, "limite al minuto"), bool(credenziale))

        chiave = request.META.get("HTTP_IDEMPOTENCY_KEY")
        if chiave and bearer and request.method == "POST":
            resp = self._idempotente(request, bearer, chiave)
        else:
            resp = self.get_response(request)

        if credenziale and (resp.status_code == 401 or (not bearer and resp.status_code == 400)):
            F.fallimento(ip)  # 400 senza Bearer = token in query (revocato se valido)
        if request.method in ("GET", "HEAD"):
            resp = _condizionale(request, resp, pubblica)
        return self._audit(request, ip, resp, bool(credenziale))

    @staticmethod
    def _audit(request, ip, resp, credenziale):
        """SEC-R12: con una credenziale, scritture, rifiuti e 429 (anche i blocchi per forza bruta, API-R21)."""
        if credenziale and (request.method != "GET" or resp.status_code in (400, 401, 403, 429)):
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
        Idempotenza.objects.filter(token_hash=th, chiave=chiave, scade_il__lte=ora).delete()  # 07 § 8
        # prenotazione prima della vista (stato_http=0 = in corso): due POST paralleli non passano entrambi
        try:
            with transaction.atomic():
                riga = Idempotenza.objects.create(
                    chiave=chiave, token_hash=th, metodo_percorso=mp, hash_corpo=hc, stato_http=IN_CORSO,
                    tipo_contenuto="", risposta=b"", scade_il=ora + timedelta(days=GIORNI_IDEMPOTENZA))
        except IntegrityError:
            prec = Idempotenza.objects.filter(token_hash=th, chiave=chiave).first()
            if prec is None or prec.stato_http == IN_CORSO:
                return JsonResponse({"detail": "richiesta con la stessa Idempotency-Key in corso"}, status=409)
            if prec.hash_corpo != hc or prec.metodo_percorso != mp:
                return JsonResponse({"detail": "Idempotency-Key già usata con un'altra richiesta"}, status=422)
            r = HttpResponse(bytes(prec.risposta), status=prec.stato_http, content_type=prec.tipo_contenuto)
            r["Idempotency-Replayed"] = "true"
            return r
        resp = None
        try:
            resp = self.get_response(request)
        finally:
            if resp is None or resp.status_code >= 500 or resp.status_code in (401, 429) or resp.streaming:
                Idempotenza.objects.filter(id=riga.id).delete()  # chiave libera per un nuovo tentativo
            else:
                Idempotenza.objects.filter(id=riga.id).update(
                    stato_http=resp.status_code, tipo_contenuto=resp.get("Content-Type", "application/json"),
                    risposta=_senza_segreti(resp.content))
        return resp


def _condizionale(request, resp, pubblica: bool):
    """API-R10 e API-R08 con le funzioni di Django (le stesse di ConditionalGetMiddleware): ETag sul corpo
    (o quello della vista, es. la campagna per il PATCH), ``If-None-Match`` → 304. Le risposte pubbliche si
    tengono in cache 5 minuti; le private solo nel client e con riconvalida."""
    if resp.status_code != 200 or resp.streaming:
        return resp
    resp["Cache-Control"] = "public, max-age=300" if pubblica else "private, no-cache"
    if not pubblica:
        resp["Vary"] = "Authorization"
    if not resp.has_header("ETag"):
        set_response_etag(resp)
    return get_conditional_response(request, etag=resp["ETag"], response=resp)


def _senza_segreti(corpo: bytes) -> bytes:
    """Il segreto del webhook compare solo nella prima risposta (07 § 4.3): mai salvato né ripetuto."""
    try:
        d = json.loads(corpo)
    except ValueError:
        return corpo
    if isinstance(d, dict) and "segreto" in d:
        d["segreto"] = None
        return json.dumps(d).encode()
    return corpo


def pulisci_idempotenza() -> int:
    n, _ = Idempotenza.objects.filter(scade_il__lt=datetime.now(timezone.utc)).delete()
    return n


__all__ = ["ApiMiddleware", "pulisci_idempotenza"]
