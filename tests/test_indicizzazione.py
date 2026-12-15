# SPDX-License-Identifier: AGPL-3.0-or-later
"""Indicizzazione e anteprime della piattaforma (08 PUB-R63..R72, 16 DEMO-R14, #30)."""
import io
import json
import re
from datetime import datetime, timezone

import pytest
from django.test import Client
from PIL import Image

from aco.campagne import servizi as S
from aco.core import archivio
from aco.pratiche.models import DocumentoRicevuto
from test_m4 import CSV, _campagna, _in_attesa, base  # noqa: F401 (fixture)

ORA = datetime(2027, 3, 5, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def server(settings, monkeypatch):
    monkeypatch.setattr(settings.CONF, "modalita", "server")
    monkeypatch.setattr(settings.CONF, "url_pubblico", "https://aco.esempio.it")


@pytest.fixture
def pubblica(base):
    c = _campagna(base, codice="pubblica-1", pubblica=True)
    S.carica_righe(c, S.righe_da_csv(CSV))
    S.prova_a_secco(c)
    S.approva(c, base.u, mezzo="web")
    S.avvia(c, attore="utente:1")
    p = c.pratiche.order_by("id").first()
    orig = archivio.salva(b"Contratto cloud, firmato da Mario Rossi", tipo_mime="text/plain")
    osc = archivio.salva(b"Contratto cloud, firmato da [OSCURATO]", tipo_mime="text/plain")
    d = DocumentoRicevuto.objects.create(pratica=p, tipo="allegato", blob=orig, blob_oscurato=osc,
                                         nome_file="contratto-cloud.txt", oscuramento="fatto", pubblico=True,
                                         revisionato_il=ORA)
    priv = _campagna(base, codice="privata-1")
    pp = _in_attesa(base, campagna=priv, ente=base.enti[3])
    return c, p, d, pp


def _jsonld(html: str) -> list[dict]:
    blocchi = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    assert blocchi, "manca il JSON-LD"
    out = []
    for b in blocchi:
        x = json.loads(b)
        assert x["@context"] == "https://schema.org"
        out += x.get("@graph", [x])
    return out


def _meta(html: str, nome: str) -> str:
    m = re.search(rf'<meta (?:name|property)="{re.escape(nome)}" content="([^"]*)"', html)
    return m.group(1) if m else ""


def test_robots_e_sitemap_istanza_vera(pubblica, server):
    c, p, d, pp = pubblica
    cl = Client()
    r = cl.get("/robots.txt").content.decode()
    assert "Disallow: /io/" in r and "Sitemap: https://aco.esempio.it/sitemap.xml" in r and "Disallow: /\n" not in r
    indice = cl.get("/sitemap.xml").content.decode()
    mappe = re.findall(r"<loc>https://aco.esempio.it(/[^<]+)</loc>", indice)
    assert "/sitemap-pagine.xml" in mappe and "/sitemap-campagne-1.xml" in mappe
    tutti = "".join(cl.get(m).content.decode() for m in mappe)
    for url in ("/accesso/", "/campagne/", "/registro/", "/campagne/pubblica-1/", f"/pratiche/{p.codice}/",
                f"/enti/{p.ente.codice_ipa}/", f"/pratiche/{p.codice}/documenti/{d.id}/scheda/"):
        assert f"<loc>https://aco.esempio.it{url}</loc>" in tutti, url
    assert "privata-1" not in tutti and pp.codice not in tutti and pp.ente.codice_ipa not in tutti  # PUB-R02
    assert cl.get("/sitemap-pratiche-2.xml").status_code == 404 and cl.get("/sitemap-segreti-1.xml").status_code == 404


def test_pagine_pubbliche_con_anteprima_e_json_ld(pubblica, server):
    c, p, d, pp = pubblica
    cl = Client()
    html = cl.get("/campagne/pubblica-1/").content.decode()
    assert _meta(html, "robots").startswith("index, follow")
    assert _meta(html, "og:image") == "https://aco.esempio.it/og/campagna/pubblica-1.png"
    assert _meta(html, "twitter:card") == "summary_large_image" and _meta(html, "og:title") == "Contratti cloud"
    assert '<link rel="canonical" href="https://aco.esempio.it/campagne/pubblica-1/">' in html
    tipi = {x["@type"] for x in _jsonld(html)}
    assert {"Dataset", "BreadcrumbList"} <= tipi
    # pratica, ente, documento
    html = cl.get(f"/pratiche/{p.codice}/").content.decode()
    ld = _jsonld(html)
    lavoro = next(x for x in ld if x["@type"] == "CreativeWork")
    assert lavoro["about"]["@type"] == "GovernmentOrganization" and lavoro["about"]["identifier"]["value"] == p.ente.codice_ipa
    assert "Mario Rossi" not in html and "RSSMRA" not in html
    html = cl.get(f"/enti/{p.ente.codice_ipa}/").content.decode()
    assert p.codice in html and pp.codice not in html
    assert any(x["@type"] == "GovernmentOrganization" for x in _jsonld(html))
    html = cl.get(f"/pratiche/{p.codice}/documenti/{d.id}/scheda/").content.decode()
    doc = next(x for x in _jsonld(html) if x["@type"] == "DigitalDocument")
    assert doc["contentUrl"].endswith(f"/pratiche/{p.codice}/documenti/{d.id}/") and "Mario Rossi" not in html
    assert cl.get(f"/pratiche/{p.codice}/documenti/{d.id}/").content == b"Contratto cloud, firmato da [OSCURATO]"
    # privati: 404, anche per immagini e schede
    assert cl.get(f"/enti/{pp.ente.codice_ipa}/").status_code == 404
    assert cl.get(f"/og/pratica/{pp.codice}.png").status_code == 404
    assert cl.get("/og/campagna/privata-1.png").status_code == 404


def test_json_ld_non_esce_dallo_script(pubblica, server):
    c, *_ = pubblica
    c.titolo = 'Cloud </script><script>alert(1)</script> & co'
    c.save(update_fields=["titolo"])
    html = Client().get("/campagne/pubblica-1/").content.decode()
    assert "<script>alert(1)" not in html
    assert any(x.get("name") == c.titolo for x in _jsonld(html))


def test_immagini_di_anteprima(pubblica, server):
    c, p, d, pp = pubblica
    cl = Client()
    for url in ("/og/sito.png", "/og/campagne.png", "/og/campagna/pubblica-1.png", f"/og/pratica/{p.codice}.png",
                f"/og/ente/{p.ente.codice_ipa}.png", f"/og/documento/{p.codice}/{d.id}.png"):
        r = cl.get(url)
        assert r.status_code == 200 and r["Content-Type"] == "image/png", url
        assert Image.open(io.BytesIO(r.content)).size == (1200, 630)


def test_area_personale_e_locale_non_si_indicizzano(base, settings):
    cl = Client()
    assert "Disallow: /\n" in cl.get("/robots.txt").content.decode()  # modalità locale
    assert cl.get("/sitemap.xml").status_code == 404
    assert _meta(cl.get("/accesso/").content.decode(), "robots") == "noindex, nofollow"


def test_llms_txt_e_manifest(pubblica, server):
    t = Client().get("/llms.txt").content.decode()
    assert t.startswith("# Accesso Civico Online") and "/api/v1/openapi.json" in t and "Contratti cloud" in t
    assert "privata-1" not in t
    m = json.loads(Client().get("/manifest.webmanifest").content)
    assert m["short_name"] == "ACO" and m["icons"]


def test_verifiche_dei_motori_solo_nomi_noti(base, server, settings, monkeypatch):
    monkeypatch.setattr(settings.CONF, "verifiche_motori",
                        {"google-site-verification": "abc123", "http-equiv-refresh": "0;url=x"})
    html = Client().get("/accesso/").content.decode()
    assert _meta(html, "google-site-verification") == "abc123" and "http-equiv-refresh" not in html


@pytest.fixture
def demo(settings, monkeypatch, server):
    monkeypatch.setattr(settings.CONF, "demo", True)
    settings.MIDDLEWARE = [*settings.MIDDLEWARE[:1], "aco.web.demo.FasciaDemo", *settings.MIDDLEWARE[1:]]


def test_demo_si_indicizza_solo_la_porta(pubblica, demo):
    """DEMO-R14: la pagina d'accesso sì, i dati inventati mai; le anteprime restano e dicono DEMO."""
    c, p, d, pp = pubblica
    cl = Client()
    r = cl.get("/accesso/")
    html = r.content.decode()
    assert "X-Robots-Tag" not in r and _meta(html, "robots").startswith("index, follow")
    assert 'id="fascia-demo"' in html and any(x["@type"] == "WebApplication" for x in _jsonld(html))
    for url in ("/campagne/", "/campagne/pubblica-1/", f"/pratiche/{p.codice}/", f"/enti/{p.ente.codice_ipa}/",
                f"/pratiche/{p.codice}/documenti/{d.id}/scheda/", f"/pratiche/{p.codice}/documenti/{d.id}/",
                "/registro/"):
        r = cl.get(url)
        assert r.status_code == 200 and r["X-Robots-Tag"] == "noindex, nofollow", url
        if "text/html" in r["Content-Type"]:
            assert _meta(r.content.decode(), "robots") == "noindex, nofollow", url
            assert _meta(r.content.decode(), "og:image"), url  # l'anteprima resta
    assert "Sitemap:" in cl.get("/robots.txt").content.decode()
    indice = cl.get("/sitemap.xml").content.decode()
    assert "/sitemap-pagine.xml" in indice and "sitemap-campagne" not in indice
    pagine = cl.get("/sitemap-pagine.xml").content.decode()
    assert "/accesso/" in pagine and "/campagne/" not in pagine
    assert cl.get("/sitemap-pratiche-1.xml").status_code == 404
    assert "istanza dimostrativa" in cl.get("/llms.txt").content.decode()
    assert cl.get("/og/campagna/pubblica-1.png").status_code == 200
