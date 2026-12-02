# SPDX-License-Identifier: AGPL-3.0-or-later
"""07: Idempotency-Key, limiti di frequenza, audit append-only, webhook (issue #12). Nessuna rete reale."""
import base64
import hashlib
import hmac
import json
import uuid

import httpx
import pytest
from django.conf import settings
from django.db import IntegrityError, connection, transaction

from aco.api import audit, webhook as W
from aco.api import token as tok
from aco.pratiche.models import Audit, AuditIp, Campagna, ConsegnaWebhook, Webhook
from test_m4 import _api, _campagna, base  # noqa: F401 (fixture)


def _post(url, t, corpo, chiave=None):
    h = {"HTTP_IDEMPOTENCY_KEY": chiave} if chiave else {}
    return _api("post", url, t, data=json.dumps(corpo), content_type="application/json", **h)


# ---------------------------------------------------------------- idempotenza (API-R07, SCH-R53)

def test_idempotency_key(base):
    t = tok.crea(base.u, "cliente")
    k = str(uuid.uuid4())
    corpo = {"codice": "idem-2027", "titolo": "Prova"}
    r1, r2 = _post("/campagne", t, corpo, k), _post("/campagne", t, corpo, k)
    assert r1.status_code == r2.status_code == 201 and r1.content == r2.content
    assert r2["Idempotency-Replayed"] == "true" and Campagna.objects.filter(codice="idem-2027").count() == 1
    assert _post("/campagne", t, corpo | {"titolo": "Altro"}, k).status_code == 422
    assert _post("/campagne", t, corpo, "non-uuid").status_code == 422
    assert _post("/campagne", t, corpo, str(uuid.uuid4())).status_code == 409  # chiave nuova: duplicato vero


# ---------------------------------------------------------------- limiti di frequenza (API-R11, R21, R29)

def test_limite_pubblico_e_token(base, monkeypatch):
    monkeypatch.setattr(settings.CONF, "limite_pubblico_minuto", 3)
    monkeypatch.setattr(settings.CONF, "limite_token_minuto", 2)
    stati = [_api("get", "/pub/campagne").status_code for _ in range(4)]
    assert stati == [200, 200, 200, 429]
    r = _api("get", "/pub/campagne")
    assert 1 <= int(r["Retry-After"]) <= 60
    t = tok.crea(base.u, "c")
    assert [_api("get", "/campagne", t).status_code for _ in range(3)] == [200, 200, 429]


def test_blocco_dopo_tentativi_falliti(base):
    falso = "aco_loc_abcdefgh_" + "x" * 40
    stati = [_api("get", "/campagne", falso).status_code for _ in range(7)]
    assert stati[:6] == [401] * 6 and stati[6] == 429
    assert _api("get", "/campagne", tok.crea(base.u, "buono")).status_code == 429  # blocco per IP, 15 minuti


def test_ip_dietro_proxy_e_ipv6(monkeypatch):
    from types import SimpleNamespace

    from aco.api import frequenza as F

    req = SimpleNamespace(META={"REMOTE_ADDR": "10.0.0.1", "HTTP_X_FORWARDED_FOR": "1.2.3.4, 10.0.0.1"})
    assert F.ip_client(req) == "10.0.0.1"  # proxy non fidato: XFF ignorato
    monkeypatch.setattr(settings.CONF, "proxy_fidati", "10.0.0.1")
    assert F.ip_client(req) == "1.2.3.4"
    assert F.gruppo("2001:db8:1:2:aaaa::1") == F.gruppo("2001:db8:1:2:bbbb::9") == "2001:db8:1:2::/64"


# ---------------------------------------------------------------- audit (SEC-R12..R16)

def test_audit_catena_append_only_e_conservazione(base):
    t = tok.crea(base.u, "c")
    _post("/campagne", t, {"codice": "audit-2027", "titolo": "A"})
    a = Audit.objects.get(azione="POST /campagne")
    assert a.canale == "api" and a.esito == "201" and a.ip_troncato == "127.0.0.0/24"
    assert AuditIp.objects.get(audit=a).ip == "127.0.0.1"
    audit.scrivi("prova", attore="utente:1", canale="cli", ip="2001:db8:1:2::5")
    assert Audit.objects.order_by("-id").first().ip_troncato == "2001:db8:1::/48"
    assert audit.verifica() == []
    for sql in ("UPDATE audit SET esito='x'", "DELETE FROM audit"):
        with pytest.raises(IntegrityError, match="append-only"), transaction.atomic(), connection.cursor() as c:
            c.execute(sql)
    # alterazione a mano (come su una copia del file): la verifica la trova
    with connection.cursor() as c:
        c.execute("DROP TRIGGER audit_no_update")
        c.execute("UPDATE audit SET azione='altro' WHERE id=%s", [a.id])
    assert a.id in audit.verifica()
    with connection.cursor() as c:
        c.execute("UPDATE audit SET azione='POST /campagne' WHERE id=%s", [a.id])
    AuditIp.objects.update(scade_il=a.quando)
    assert audit.conservazione() == 2 and not AuditIp.objects.exists()
    assert audit.verifica() == []


# ---------------------------------------------------------------- webhook (07 § 6, API-R24..R28)

def _ricevente(risposte):
    ricevute = []

    def gestore(req: httpx.Request):
        ricevute.append(req)
        return httpx.Response(risposte.pop(0) if risposte else 200)
    return httpx.MockTransport(gestore), ricevute


def _verifica_firma(segreto, req):
    wid, ts = req.headers["webhook-id"], req.headers["webhook-timestamp"]
    mac = hmac.new(base64.b64decode(segreto.removeprefix("whsec_")), f"{wid}.{ts}.".encode() + req.content,
                   hashlib.sha256).digest()
    return req.headers["webhook-signature"] == "v1," + base64.b64encode(mac).decode()


def _sospesa(c):
    from aco.core import eventi

    with transaction.atomic():
        eventi.scrivi("campagna.sospesa", campagna_id=c.id, dati={"motivo": "prova", "da": "in_invio"})


def _scadute():
    ConsegnaWebhook.objects.update(prossimo_il="2000-01-01T00:00:00Z")


@pytest.mark.parametrize("url", ["http://esempio.it/h", "https://10.0.0.5/h", "https://[fd00::1]/h",
                                 "https://127.0.0.1/h", "https://[::ffff:192.168.1.1]/h", "https://100.64.1.1/",
                                 "https://u:p@esempio.it/"])
def test_webhook_url_rifiutati(base, url):
    _campagna(base)
    t = tok.crea(base.u, "c")
    assert _post("/webhook", t, {"campagna": "cloud-2027", "url": url}).status_code == 400


def test_webhook_consegna_firma_tentativi(base, monkeypatch):
    monkeypatch.setattr(W, "risolvi", lambda h, p: ["93.184.216.34"])
    c = _campagna(base)
    t = tok.crea(base.u, "c")
    r = _post("/webhook", t, {"campagna": c.codice, "url": "https://ricevente.esempio.it/aco",
                              "eventi": ["campagna.sospesa"]})
    assert r.status_code == 201
    segreto = r.json()["segreto"]
    assert "segreto" not in _api("get", "/webhook", t).json()[0]
    assert _post("/webhook", t, {"campagna": c.codice, "url": "https://x.esempio.it/", "eventi": ["boh"]}
                 ).status_code == 400
    _sospesa(c)
    trasporto, ricevute = _ricevente([500, 500, 500])
    for _ in range(4):
        W.consegna_tutte(trasporto=trasporto)
        _scadute()
    assert len(ricevute) == 4 and len({q.headers["webhook-id"] for q in ricevute}) == 1
    q = ricevute[-1]
    assert q.url.host == "93.184.216.34" and q.headers["host"] == "ricevente.esempio.it"
    assert q.extensions["sni_hostname"] == "ricevente.esempio.it"
    assert _verifica_firma(segreto, q)
    d = json.loads(q.content)
    assert d["tipo"] == "campagna.sospesa" and d["campagna"] == c.codice and set(d["dati"]) <= W.CAMPI_DATI
    assert ConsegnaWebhook.objects.get().stato == "consegnata"
    assert W.consegna_tutte(trasporto=trasporto)["accodate"] == 0  # nessun duplicato


def test_webhook_disattivato_dopo_6_fallimenti(base, monkeypatch):
    monkeypatch.setattr(W, "risolvi", lambda h, p: ["93.184.216.34"])
    c = _campagna(base)
    w, _ = W.crea(c, base.u, "https://ricevente.esempio.it/")
    _sospesa(c)
    trasporto, ricevute = _ricevente([500] * 20)
    for _ in range(8):
        W.consegna_tutte(trasporto=trasporto)
        _scadute()
    assert len(ricevute) == 6
    w.refresh_from_db()
    assert w.stato == "disattivato" and ConsegnaWebhook.objects.get().stato == "fallita"


def test_webhook_dns_rebinding(base, monkeypatch):
    """Un nome che prima dà un IP pubblico e poi 127.0.0.1 non produce mai una connessione a 127.0.0.1."""
    risposte = iter([["93.184.216.34"], ["127.0.0.1"], ["::1", "93.184.216.34"]])
    monkeypatch.setattr(W, "risolvi", lambda h, p: next(risposte))
    trasporto, ricevute = _ricevente([])
    assert W.invia("https://cattivo.esempio.it/", {}, b"{}", trasporto=trasporto) == 200
    for _ in range(2):
        with pytest.raises(W.WebhookNonValido):
            W.invia("https://cattivo.esempio.it/", {}, b"{}", trasporto=trasporto)
    assert [q.url.host for q in ricevute] == ["93.184.216.34"]
