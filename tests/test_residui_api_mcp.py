# SPDX-License-Identifier: AGPL-3.0-or-later
"""#12 e #14: ETag (API-R10, R08), ambiti dei token (MCP-R13), PATCH della campagna, riesame in blocco via API,
MCP su HTTP con token (MCP-R12), prova_campagna e crea_bozza_pratica (MCP-R18), SEC-R09, ancora pubblica
dell'audit (SEC-R15), esportazione in blocco (DLP-R01). Nessun invio."""
import asyncio
import io
import json
import uuid
import zipfile

import pytest
from django.test import Client

from aco.api import token as tok
from aco.campagne import servizi as S
from aco.cli.principale import main
from aco.core.models import Evento, Utente
from aco.pratiche import transizioni as tr
from aco.pratiche.models import ApiToken, Audit, Pratica, SlotInvio
from test_m4 import ORA, _api, _campagna, _in_attesa, base  # noqa: F401 (fixture)
from test_web import _entra


def _pronta(b, codice="cloud-2027", **kw):
    c = _campagna(b, codice=codice, **kw)
    S.carica_righe(c, [{"codice_ipa": "c_000", "cig": "1234567890"}, {"codice_ipa": "c_001", "cig": "ABCDEF1234"}])
    return c


# ---------------------------------------------------------------- ETag e cache (API-R10, R08)

def test_etag_e_304_su_pubbliche_e_private(base):
    c = _pronta(base, pubblica=True)
    S.prova_a_secco(c)
    S.approva(c, base.u, mezzo="web")
    S.avvia(c, attore="utente:1")
    r = _api("get", "/pub/campagne/cloud-2027/eventi")
    assert r.status_code == 200 and r["Cache-Control"] == "public, max-age=300" and r["ETag"]
    r2 = Client().get("/api/v1/pub/campagne/cloud-2027/eventi", HTTP_IF_NONE_MATCH=r["ETag"])
    assert r2.status_code == 304 and not r2.content
    assert Client().get("/api/v1/pub/campagne/cloud-2027/eventi", HTTP_IF_NONE_MATCH='"altro"').status_code == 200
    t = tok.crea(base.u, "cliente")
    r = _api("get", "/pratiche", t)
    assert r["Cache-Control"] == "private, no-cache" and "Authorization" in r["Vary"]
    assert Client().get("/api/v1/pratiche", HTTP_AUTHORIZATION=f"Bearer {t}",
                        HTTP_IF_NONE_MATCH=r["ETag"]).status_code == 304
    assert "ETag" not in _api("get", "/pub/campagne/inesistente")


# ---------------------------------------------------------------- ambiti dei token (MCP-R13)

def test_ambiti_dei_token(base, capsys):
    t = tok.crea(base.u, "tutto")
    assert ApiToken.objects.get(prefisso=t.split("_")[2]).ambiti == ["api", "mcp"]
    solo_mcp = tok.crea(base.u, "assistente", ambiti=["mcp"])
    r = _api("get", "/campagne", solo_mcp)
    assert r.status_code == 403 and "ambito" in r.json()["detail"]
    assert _api("get", "/campagne", t).status_code == 200
    with pytest.raises(ValueError):
        tok.crea(base.u, "x", ambiti=["campagne"])
    with pytest.raises(ValueError):
        tok.crea(base.u, "x", ambiti=[])
    assert main(["token", "crea", "solo-api", "--ambito", "api"]) == 0
    assert ApiToken.objects.get(nome="solo-api").ambiti == ["api"]
    capsys.readouterr()
    assert main(["token", "elenco"]) == 0
    assert '"ambiti"' in capsys.readouterr().out


def test_migrazione_converte_gli_ambiti_vecchi(base):
    from importlib import import_module

    from django.apps import apps

    tok.crea(base.u, "vecchio")
    ApiToken.objects.update(ambiti=["campagne", "pratiche"])
    import_module("aco.pratiche.migrations.0007_ancora_pubblica_ambiti_token").ambiti(apps, None)
    assert list(ApiToken.objects.values_list("ambiti", flat=True)) == [["api", "mcp"]]


# ---------------------------------------------------------------- PATCH della campagna (07 § 4.2, API-R08)

def test_patch_campagna_con_if_match(base):
    t = tok.crea(base.u, "cliente")
    c = _pronta(base)
    S.prova_a_secco(c)
    assert S.Campagna.objects.get(id=c.id).stato == "prova_a_secco"
    g = _api("get", "/campagne/cloud-2027", t)
    etag = g["ETag"]
    corpo = json.dumps({"titolo": "Contratti cloud 2027", "limiti": {"invii_giorno_campagna": 100}})
    patch = lambda **h: Client().patch("/api/v1/campagne/cloud-2027", corpo, content_type="application/json",  # noqa: E731
                                       HTTP_AUTHORIZATION=f"Bearer {t}", **h)
    assert patch().status_code == 428
    assert patch(HTTP_IF_MATCH='"vecchio"').status_code == 412
    r = patch(HTTP_IF_MATCH=etag)
    assert r.status_code == 200, r.content
    d = r.json()
    assert d["titolo"] == "Contratti cloud 2027" and d["stato"] == "bozza"  # la prova va ripetuta (CAM-R12)
    assert d["limiti"]["invii_giorno_campagna"] == 100 and r["ETag"] != etag
    assert patch(HTTP_IF_MATCH=etag).status_code == 412  # ETag ormai vecchio
    ev = Evento.objects.filter(campagna_id=c.id, tipo="campagna.modificata").get()
    assert ev.dati["campi"] == ["limiti", "titolo"] and ev.dati["stato_prima"] == "prova_a_secco"
    assert Audit.objects.filter(azione="PATCH /campagne/cloud-2027", esito="200").exists()
    # limiti più larghi dell'istanza: rifiutati (CAM-R05)
    largo = Client().patch("/api/v1/campagne/cloud-2027", json.dumps({"limiti": {"invii_giorno_campagna": 9999}}),
                           content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {t}", HTTP_IF_MATCH=r["ETag"])
    assert largo.status_code == 409
    # dopo l'approvazione non si modifica più
    S.prova_a_secco(c)
    S.approva(c, base.u, mezzo="web")
    etag = _api("get", "/campagne/cloud-2027", t)["ETag"]
    assert patch(HTTP_IF_MATCH=etag).status_code == 409
    altro = Utente.objects.create(email="b@esempio.it", nome_visibile="B", creato_il=ORA)
    assert Client().patch("/api/v1/campagne/cloud-2027", corpo, content_type="application/json",
                          HTTP_AUTHORIZATION=f"Bearer {tok.crea(altro, 'x')}", HTTP_IF_MATCH=etag).status_code == 404


# ---------------------------------------------------------------- riesame in blocco via API (WF-R09, API-R22)

def test_riesame_in_blocco_api_anteprima_e_conferma_solo_web(base):
    t = tok.crea(base.u, "cliente")
    c = _pronta(base)
    silenzio = _in_attesa(base, campagna=c)
    tr.transita(silenzio, "riesame_da_decidere", "silenzio", esito_parziale="silenzio")
    diniego = _in_attesa(base, campagna=c, ente=base.enti[1])
    tr.transita(diniego, "riesame_da_decidere", "prova", esito_parziale="diniego_motivato")
    r = _api("get", "/campagne/cloud-2027/riesame", t).json()
    assert r["totale"] == 1 and r["pratiche"] == [silenzio.codice] and r["fuori_dal_blocco"]["totale"] == 1
    assert _api("post", "/campagne/cloud-2027/riesame", t).status_code == 403
    assert Pratica.objects.get(id=silenzio.id).stato == "riesame_da_decidere"  # nulla è partito


# ---------------------------------------------------------------- bozza di pratica e prova via REST e MCP

def _chiama(s, nome, **a):
    r = asyncio.run(s.call_tool(nome, a))
    assert not r.is_error, r
    if r.structured_content is not None:
        return r.structured_content.get("result", r.structured_content)
    return json.loads(r.content[0].text)


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_bozza_e_prova_stesse_funzioni_in_rest_e_mcp(base):
    from test_pratiche import _svuota_append_only

    try:
        _bozza_e_prova(base)
    finally:
        _svuota_append_only()


def _bozza_e_prova(base):
    from aco.mcp import crea_server

    t = tok.crea(base.u, "cliente")
    s = crea_server(base.u)
    chiave = str(uuid.uuid4())
    b = _chiama(s, "crea_bozza_pratica", codice_ipa="c_002", documenti=["contratti cloud 2025"],
                chiave_idempotenza=chiave)
    assert b["stato"] == "bozza" and b["url_approvazione"].endswith(f"/io/pratiche/{b['codice']}/")
    assert b["data_prevista"]
    assert _chiama(s, "crea_bozza_pratica", codice_ipa="c_002", documenti=["contratti cloud 2025"],
                   chiave_idempotenza=chiave)["codice"] == b["codice"]  # stessa chiave, stessa bozza
    p = Pratica.objects.get(codice=b["codice"])
    assert p.stato == "bozza" and p.richiedente_id == base.r.id and not SlotInvio.objects.exists()
    ev = Evento.objects.get(pratica_id=p.id, tipo="pratica.bozza_creata")
    assert ev.dati["origine"] == "mcp" and ev.attore == f"locale:{base.u.id}"
    assert _chiama(s, "crea_bozza_pratica", codice_ipa="c_zzz", documenti=["x"],
                   chiave_idempotenza=str(uuid.uuid4())) == {"errore": "non trovato"}
    assert "documenti" in _chiama(s, "crea_bozza_pratica", codice_ipa="c_002", documenti=[],
                                  chiave_idempotenza=str(uuid.uuid4()))["errore"]
    # stessa funzione da REST
    r = _api("post", "/pratiche", t, data={"codice_ipa": "c_003", "documenti": ["delibere"]},
             content_type="application/json")
    assert r.status_code == 201 and r.json()["stato"] == "bozza"
    assert _api("post", "/pratiche", t, data={"codice_ipa": "c_003", "documenti": []},
                content_type="application/json").status_code == 422
    # prova a secco: stessa risposta via MCP e REST, nessun invio
    c = _pronta(base)
    via_mcp = _chiama(s, "prova_campagna", codice=c.codice)
    via_rest = _api("post", f"/campagne/{c.codice}/prova", t).json()
    assert via_mcp["esito"] == via_rest["esito"] == "ok"
    assert via_mcp["calendario"] == via_rest["calendario"] and not SlotInvio.objects.exists()
    S.prova_a_secco(c)
    S.approva(c, base.u, mezzo="web")
    assert "prova a secco solo prima" in _chiama(s, "prova_campagna", codice=c.codice)["errore"]
    assert Audit.objects.filter(azione="mcp.crea_bozza_pratica", attore=f"locale:{base.u.id}").count() == 4


def test_elenco_esatto_degli_strumenti_mcp(base):
    """13 CA-2: allow-list dei nomi per profilo; ogni nome in più fa fallire il test."""
    from aco.mcp import crea_server

    pub = {"elenca_campagne", "dettaglio_campagna", "cerca_pratiche", "pratica_pubblica", "statistiche_campagna",
           "elenca_categorie", "categoria_richiesta",
           "eventi_campagna", "cerca_enti"}
    priv = pub | {"campagne_proprie", "campagna_propria", "elenca_pratiche", "pratica", "messaggi_pratica", "eventi",
                  "coda_revisioni", "coda_da_classificare", "classifica_risposta", "prova_campagna",
                  "crea_bozza_pratica"}
    assert {t.name for t in asyncio.run(crea_server(None).list_tools())} == pub
    strumenti = {t.name: t for t in asyncio.run(crea_server(base.u).list_tools())}
    assert set(strumenti) == priv
    assert strumenti["crea_bozza_pratica"].annotations.read_only_hint is False


# ---------------------------------------------------------------- MCP su HTTP con token (MCP-R12)

@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_mcp_http_pubblico_e_privato_con_token(base):
    from test_pratiche import _svuota_append_only

    try:
        _mcp_http(base)
    finally:
        _svuota_append_only()


def _rpc(metodo, params=None, i=1):
    return {"jsonrpc": "2.0", "id": i, "method": metodo, "params": params or {}}


def _mcp_http(base):
    import httpx
    from django.core.asgi import get_asgi_application

    from aco.mcp_http import Applicazione

    app = Applicazione(get_asgi_application())
    t = tok.crea(base.u, "assistente", ambiti=["mcp"])
    solo_api = tok.crea(base.u, "cliente", ambiti=["api"])
    esposto = tok.crea(base.u, "esposto")
    _pronta(base, codice="privata-http")
    h = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}

    async def prova():
        async with app.avvia():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://127.0.0.1:8765") as cl:
                post = lambda url, corpo, **x: cl.post(url, json=corpo, headers={**h, **x})  # noqa: E731
                r = await post("/mcp/pub", _rpc("tools/list"))
                assert r.status_code == 200, r.text
                nomi = {x["name"] for x in r.json()["result"]["tools"]}
                assert "elenca_campagne" in nomi and "pratica" not in nomi
                assert (await post("/mcp", _rpc("tools/list"))).status_code == 401
                assert (await post("/mcp", _rpc("tools/list"), Authorization="Bearer aco_loc_finto_x")).status_code == 401
                assert (await post("/mcp", _rpc("tools/list"), Authorization=f"Bearer {solo_api}")).status_code == 403
                r = await post("/mcp", _rpc("tools/list"), Authorization=f"Bearer {t}")
                assert r.status_code == 200, r.text
                assert {"prova_campagna", "crea_bozza_pratica"} <= {x["name"] for x in r.json()["result"]["tools"]}
                r = await post("/mcp", _rpc("tools/call", {"name": "campagne_proprie", "arguments": {}}),
                               Authorization=f"Bearer {t}")
                testo = json.dumps(r.json()["result"])
                assert "privata-http" in testo
                r = await cl.post(f"/mcp?token={esposto}", json=_rpc("tools/list"), headers=h)
                assert r.status_code == 400
                assert (await cl.get("/salute")).text == "ok"  # il resto va a Django
    asyncio.run(prova())
    pref = t.split("_")[2]
    assert Audit.objects.filter(azione="mcp.campagne_proprie", attore=f"token:{pref}").exists()
    assert Audit.objects.filter(azione="mcp.http /mcp", esito="401").count() == 1  # solo quello con un token
    assert Audit.objects.filter(azione="mcp.http /mcp", esito="403").exists()
    assert ApiToken.objects.get(prefisso=esposto.split("_")[2]).revocato_il is not None  # API-R19


def test_serve_monta_mcp_solo_se_abilitato(settings, monkeypatch):
    from aco.cli import comandi
    from aco.mcp_http import Applicazione

    monkeypatch.setattr(settings.CONF, "mcp_abilitato", False)
    assert not isinstance(comandi.applicazione_asgi(), Applicazione)
    monkeypatch.setattr(settings.CONF, "mcp_abilitato", True)
    assert isinstance(comandi.applicazione_asgi(), Applicazione)


# ---------------------------------------------------------------- SEC-R09 e ancora pubblica (SEC-R15)

def test_lettura_del_documento_scrive_audit_con_motivo(base):
    from aco.pratiche import pdf as pdf_mod
    from aco.pratiche.servizi import crea_pratica

    e = base.enti[0]
    p = crea_pratica(ente=e, richiedente=base.r, casella=base.cas,
                     template_versione=pdf_mod.template_versione("richiesta_generalizzato"),
                     tipo_accesso="generalizzato", oggetto="Richiesta", variabili={"documenti": ["x"]},
                     pec_destinatario=e.pec_istituzionale, motivo_instradamento="x")
    pdf_mod.genera(p, "richiesta_generalizzato")
    a = Audit.objects.get(azione="documento.lettura")
    assert a.motivo == f"richiesta_generalizzato pratica {p.codice}" and a.oggetto.startswith("documento:")
    # il fac-simile della prova a secco non legge il documento
    c = _pronta(base)
    S.prova_a_secco(c)
    S.anteprima_pdf(c, "c_000")
    assert Audit.objects.filter(azione="documento.lettura").count() == 1


def test_ancora_dell_audit_nel_registro_pubblico(base, settings):
    from datetime import date

    from aco.cli import comandi

    (settings.DATI / "stato" / f"audit-{date.today().isoformat()}.txt").unlink(missing_ok=True)
    comandi.conservazione()
    ev = Evento.objects.get(tipo="audit.ancora")
    assert ev.pubblico and ev.campagna_id is None
    voci = _api("get", "/pub/registro").json()["items"]
    assert [v["tipo"] for v in voci] == ["audit.ancora"] and voci[0]["dati"]["hash"]
    from django.db import IntegrityError

    from aco.core import eventi
    with pytest.raises(IntegrityError, match="EVENTO_NON_PUBBLICABILE"):
        eventi.scrivi("campagna.creata", dati={}, pubblico=True)  # le altre restano vietate


# ---------------------------------------------------------------- esportazione in blocco (#14, DLP-R01)

def test_esportazione_in_blocco_web_e_cli(base, settings, capsys):
    p1 = _in_attesa(base)
    p2 = _in_attesa(base, ente=base.enti[1])
    altro = Utente.objects.create(email="b@esempio.it", nome_visibile="B", creato_il=ORA)
    web = _entra(base.u)
    r = web.get("/io/esporta/")
    assert r.status_code == 200 and b"<strong>2</strong>" in r.content
    r = web.post("/io/esporta/")
    assert r.status_code == 200 and r["Cache-Control"] == "no-store"
    with zipfile.ZipFile(io.BytesIO(b"".join(r.streaming_content))) as z:
        nomi = z.namelist()
        indice = json.loads(z.read("manifest.json"))
    assert {i["pratica"] for i in indice["pratiche"]} == {p1.codice, p2.codice}
    assert f"{p1.codice}/manifest.json" in nomi and f"{p2.codice}/eventi.jsonl" in nomi
    assert Evento.objects.filter(tipo="pratica.esportata", dati__blocco=True).count() == 2
    assert not [f for f in (settings.DATI / "esportazioni").iterdir() if f.name.startswith("tmp")]  # già sparito
    r = _entra(altro).post("/io/esporta/")
    with zipfile.ZipFile(io.BytesIO(b"".join(r.streaming_content))) as z:
        assert json.loads(z.read("manifest.json")) == {"pratiche": []}  # nessuna pratica di altri
    assert main(["pratica", "zip", "--tutte", "--utente", base.u.email]) == 0
    out = settings.DATI / "esportazioni" / "pratiche.zip"
    with zipfile.ZipFile(out) as z:
        assert len(json.loads(z.read("manifest.json"))["pratiche"]) == 2
    capsys.readouterr()
    assert main(["pratica", "zip"]) == 1 and "--tutte" in capsys.readouterr().out
