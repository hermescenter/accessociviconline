# SPDX-License-Identifier: AGPL-3.0-or-later
"""Webhook delle campagne (07 § 6, API-R24..R28).

Firma compatibile con *Standard Webhooks* (``hmac`` della stdlib, segreto ``whsec_<base64>``): il ricevente
può verificarla con la libreria ``standardwebhooks``. Consegna «almeno una volta» con il job huey
``webhook_consegna``. Contro SSRF e DNS rebinding il nome si risolve **una volta**, si controllano tutti
gli IP e ci si connette a quell'IP con SNI e ``Host`` del nome originale (httpx ``sni_hostname``).
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from django.db import transaction
from django.db.models import Max

from aco.core import eventi
from aco.core.models import Evento
from aco.pratiche.models import ConsegnaWebhook, Pratica, Webhook

EVENTI = ("pratica.creata", "pratica.pianificata", "pec.accettata", "pec.non_accettata", "pec.consegnata",
          "pec.mancata_consegna", "risposta.ricevuta", "risposta.classificata", "pratica.scaduta",
          "pratica.chiusa", "revisione.richiesta", "campagna.sospesa",
          "estrazione.completata")  # API-R24: mai rinominati; estrazione.completata da 20 ANR-R41
ATTESE_S = (60, 300, 1800, 7200, 21600, 86400)  # API-R27: dopo il fallimento n-esimo
MAX_FALLIMENTI = 6
TIMEOUT_S = 10
# Solo metadati, mai dati del richiedente né testi (API-R25)
CAMPI_DATI = {"da", "a", "transizione", "stato_pec", "consegna_il", "scadenza_ente", "ricevuta_sha256",
              "tipo", "esito", "revisione_id", "messaggio_id", "classificazione_id",
              # 20 ANR-R41: solo identificatori e conteggi, mai i valori estratti
              "estrazione_id", "schema", "schema_versione", "documento_sha256", "stato", "campi_validi",
              "campi_non_validi"}


class WebhookNonValido(ValueError):
    pass


def _ip_vietato(a: ipaddress._BaseAddress) -> bool:
    if a.version == 6 and a.ipv4_mapped:
        return _ip_vietato(a.ipv4_mapped)
    if a.version == 4 and a in ipaddress.ip_network("100.64.0.0/10"):
        return True
    return not a.is_global or a.is_multicast or a.is_reserved or a.is_unspecified


def controlla_url(url: str) -> tuple[str, int, str]:
    """Solo https, niente credenziali, niente IP vietati scritti nell'URL (API-R28)."""
    u = urlsplit(url)
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        raise WebhookNonValido("URL del webhook: solo https://nome/percorso, senza credenziali")
    try:
        if _ip_vietato(ipaddress.ip_address(u.hostname)):
            raise WebhookNonValido(f"indirizzo non ammesso: {u.hostname}")
    except ValueError as e:
        if isinstance(e, WebhookNonValido):
            raise
    return u.hostname, u.port or 443, (u.path or "/") + (f"?{u.query}" if u.query else "")


def risolvi(host: str, porta: int) -> list[str]:
    return sorted({i[4][0] for i in socket.getaddrinfo(host, porta, type=socket.SOCK_STREAM)})


def firma(segreto: str, wid: str, ts: int, corpo: str) -> str:
    chiave = base64.b64decode(segreto.removeprefix("whsec_"))
    mac = hmac.new(chiave, f"{wid}.{ts}.{corpo}".encode(), hashlib.sha256).digest()
    return "v1," + base64.b64encode(mac).decode()


# ---------------------------------------------------------------- gestione

def crea(campagna, utente, url: str, eventi_scelti: list[str] | None = None) -> tuple[Webhook, str]:
    """Restituisce il webhook e il segreto in chiaro (mostrato solo ora)."""
    controlla_url(url)
    scelti = list(eventi_scelti or EVENTI)
    if ignoti := sorted(set(scelti) - set(EVENTI)):
        raise WebhookNonValido(f"eventi non sottoscrivibili: {', '.join(ignoti)}")
    segreto = "whsec_" + base64.b64encode(secrets.token_bytes(32)).decode()
    ultimo = Evento.objects.aggregate(m=Max("id"))["m"] or 0
    w = Webhook.objects.create(campagna=campagna, creato_da=utente, url=url, eventi=scelti, segreto=segreto,
                               ultimo_evento_id=ultimo, creato_il=datetime.now(timezone.utc))
    return w, segreto


def descrivi(w: Webhook) -> dict:
    return {"id": w.id, "campagna": w.campagna.codice, "url": w.url, "eventi": w.eventi, "stato": w.stato,
            "creato_il": w.creato_il, "in_attesa": w.consegne.filter(stato="in_attesa").count()}


# ---------------------------------------------------------------- dagli eventi interni ai nomi pubblici

def nome_pubblico(ev: Evento) -> str | None:
    t, d = ev.tipo, ev.dati or {}
    if t in ("pratica.creata", "pec.accettata", "pec.consegnata", "risposta.ricevuta", "risposta.classificata",
             "campagna.sospesa", "estrazione.completata"):
        return t
    if t == "pec.errore":
        return "pec.mancata_consegna" if d.get("stato_pec") == "mancata_consegna" else "pec.non_accettata"
    if t == "scadenza.superata":
        return "pratica.scaduta"
    if t == "revisione.aperta":
        return "revisione.richiesta"
    if t == "pratica.stato_cambiato":
        return {"in_coda": "pratica.pianificata", "chiusa": "pratica.chiusa"}.get(d.get("a"))
    return None


def corpo(ev: Evento, nome: str, campagna_codice: str) -> str:
    p = Pratica.objects.filter(id=ev.pratica_id).select_related("ente").first() if ev.pratica_id else None
    return json.dumps({
        "id": f"evt_{ev.id:09d}", "tipo": nome, "versione": 1, "creato_il": ev.avvenuto_il.isoformat(),
        "campagna": campagna_codice, "pratica": p.codice if p else None,
        "ente": p.ente.codice_ipa if p and p.ente_id else None,
        "dati": {k: v for k, v in (ev.dati or {}).items() if k in CAMPI_DATI},
    }, ensure_ascii=False, separators=(",", ":"), default=str)


def accoda() -> int:
    """Crea le consegne per gli eventi nuovi di ogni webhook attivo (idempotente: vincolo unico)."""
    n = 0
    ora = datetime.now(timezone.utc)
    for w in Webhook.objects.filter(stato="attivo").select_related("campagna"):
        with transaction.atomic():
            ultimo = w.ultimo_evento_id
            for ev in Evento.objects.filter(campagna_id=w.campagna_id, id__gt=w.ultimo_evento_id).order_by("id"):
                ultimo = ev.id
                nome = nome_pubblico(ev)
                if nome in w.eventi:
                    _, nuova = ConsegnaWebhook.objects.get_or_create(
                        webhook=w, evento_id=ev.id, defaults={"corpo": corpo(ev, nome, w.campagna.codice),
                                                              "prossimo_il": ora})
                    n += nuova
            Webhook.objects.filter(id=w.id).update(ultimo_evento_id=ultimo)
    return n


# ---------------------------------------------------------------- invio

def invia(url: str, intestazioni: dict, dati: bytes, *, trasporto=None) -> int:
    """POST verso l'IP risolto una sola volta; nessun redirect. Restituisce lo stato HTTP."""
    host, porta, percorso = controlla_url(url)
    ips = risolvi(host, porta)
    if not ips:
        raise WebhookNonValido(f"nessun indirizzo per {host}")
    vietati = [ip for ip in ips if _ip_vietato(ipaddress.ip_address(ip))]
    if vietati:
        raise WebhookNonValido(f"{host} risolve in indirizzi non ammessi: {', '.join(vietati)}")
    ultimo = None
    for ip in ips:  # host misti IPv4/IPv6: si prova l'indirizzo successivo se la connessione non parte
        dest = f"https://{'[' + ip + ']' if ':' in ip else ip}:{porta}{percorso}"
        try:
            with httpx.Client(transport=trasporto, timeout=TIMEOUT_S, follow_redirects=False) as c:
                r = c.post(dest, content=dati,
                           headers={**intestazioni, "Host": host if porta == 443 else f"{host}:{porta}"},
                           extensions={"sni_hostname": host})
            break
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            ultimo = e
    else:
        raise ultimo
    return r.status_code


def consegna(c: ConsegnaWebhook, *, trasporto=None) -> bool:
    w = c.webhook
    wid = json.loads(c.corpo)["id"]
    ts = int(time.time())
    ora = datetime.now(timezone.utc)
    try:
        stato = invia(w.url, {"content-type": "application/json", "webhook-id": wid, "webhook-timestamp": str(ts),
                              "webhook-signature": firma(w.segreto, wid, ts, c.corpo)},
                      c.corpo.encode(), trasporto=trasporto)
        errore = None if 200 <= stato < 300 else f"HTTP {stato}"
    except (httpx.HTTPError, OSError, WebhookNonValido) as e:
        errore = f"{type(e).__name__}: {e}"[:500]
    with transaction.atomic():
        if errore is None:
            ConsegnaWebhook.objects.filter(id=c.id).update(stato="consegnata", consegnata_il=ora,
                                                           tentativi=c.tentativi + 1, ultimo_errore=None)
            return True
        n = c.tentativi + 1
        if n >= MAX_FALLIMENTI:
            ConsegnaWebhook.objects.filter(id=c.id).update(stato="fallita", tentativi=n, ultimo_errore=errore)
            if Webhook.objects.filter(id=w.id, stato="attivo").update(stato="disattivato"):
                # la notifica al proprietario passa dagli eventi (canali di notifica in M6)
                eventi.scrivi("webhook.disattivato", campagna_id=w.campagna_id,
                              dati={"webhook_id": w.id, "consegna_id": c.id, "errore": errore})
        else:
            ConsegnaWebhook.objects.filter(id=c.id).update(
                tentativi=n, ultimo_errore=errore, prossimo_il=ora + timedelta(seconds=ATTESE_S[n - 1]))
    return False


def consegna_tutte(*, trasporto=None, limite: int = 200) -> dict:
    """Due esecuzioni sovrapposte possono consegnare due volte: ammesso, la consegna è «almeno una volta»
    e il cliente deduplica su ``webhook-id`` (API-R27)."""
    accodate = accoda()
    ora = datetime.now(timezone.utc)
    esiti = {"accodate": accodate, "consegnate": 0, "fallite": 0}
    for c in (ConsegnaWebhook.objects.filter(stato="in_attesa", prossimo_il__lte=ora, webhook__stato="attivo")
              .select_related("webhook").order_by("prossimo_il")[:limite]):
        esiti["consegnate" if consegna(c, trasporto=trasporto) else "fallite"] += 1
    return esiti
