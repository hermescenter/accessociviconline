# SPDX-License-Identifier: AGPL-3.0-or-later
"""Collaudo in un browser vero (08 PUB-R08, #14): Playwright con Chrome/Chromium, telefono e computer.

Accessibilità di base con axe-core (axe-playwright-python): nessuna violazione «critical» o «serious».
Si salta se manca l'extra ``[browser]`` o un browser: in CI va installato con ``playwright install chromium``.
Nessun invio reale: le risposte dell'ente sono messaggi finti nel database.

Niente server in un altro thread: il registro degli eventi è append-only (trigger), quindi un database
transazionale non si può svuotare fra i test. Le richieste del browser verso ``http://aco.test`` le
serve il client di test di Django nello stesso thread e nella stessa transazione (``page.route``);
il foglio di stile dal CDN passa dalla rete se c'è.
"""
import os
import shutil
from urllib.parse import urljoin, urlsplit

import pytest
from django.db import connections
from django.test import Client

sync_api = pytest.importorskip("playwright.sync_api")
axe_mod = pytest.importorskip("axe_playwright_python.sync_playwright")

from test_m4 import DINIEGO, _in_attesa, _risposta, base  # noqa: E402,F401 (fixture)

PW = "password-lunga-123"
GRAVI = {"critical", "serious"}
SCHERMI = {"computer": {"viewport": {"width": 1280, "height": 900}},
           "telefono": {"viewport": {"width": 375, "height": 740}, "is_mobile": True, "has_touch": True,
                        "device_scale_factor": 2}}


def _lancia(p):
    for kw in ({}, {"channel": "chrome"}, {"channel": "chromium"}):
        try:
            return p.chromium.launch(**kw)
        except Exception:  # browser non scaricato: si prova il Chrome di sistema
            continue
    if shutil.which("google-chrome") is None:
        pytest.skip("nessun browser per Playwright (playwright install chromium)")
    pytest.skip("browser non avviabile")


def _axe(pagina, nome):
    ris = axe_mod.Axe().run(pagina)
    gravi = [v for v in ris.response["violations"] if v.get("impact") in GRAVI]
    # nel messaggio anche gli elementi in violazione e il motivo, per correggere senza rifare l'analisi a mano
    assert not gravi, f"{nome}: " + "; ".join(
        f"{v['id']} ({v['impact']}): {v['help']} " + ", ".join(
            f"{n['target']} {((n.get('any') or [{}])[0].get('message') or '')[:120]}" for n in v["nodes"][:4])
        for v in gravi)
    assert pagina.evaluate("document.documentElement.lang") == "it"
    # niente scorrimento orizzontale della pagina (telefono)
    assert pagina.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), f"{nome}: esce dallo schermo"


BASE = "http://aco.test"
_CONNESSIONE = {}


def _stessa_connessione():
    """Playwright cambia il contesto (greenlet): si rimette la connessione della transazione del test."""
    connections["default"] = _CONNESSIONE["default"]


def _servi(route, request):
    """Inoltra la richiesta del browser al client di Django; i cookie li tiene il browser.

    Chrome non intercetta i redirect serviti da ``route.fulfill``: i 3xx si seguono qui (GET), quindi
    dopo un POST l'indirizzo nel browser resta quello del modulo; le verifiche guardano la pagina.
    """
    u = urlsplit(request.url)
    _stessa_connessione()
    if u.netloc != "aco.test":
        return route.continue_()
    h = request.headers
    c = Client(enforce_csrf_checks=True, HTTP_USER_AGENT=h.get("user-agent", ""), SERVER_NAME="aco.test")
    c.cookies.load(h.get("cookie", ""))
    extra = {"HTTP_REFERER": h.get("referer", "")}
    if h.get("x-csrftoken"):
        extra["HTTP_X_CSRFTOKEN"] = h["x-csrftoken"]
    path = u.path + (f"?{u.query}" if u.query else "")
    r = c.generic(request.method, path, data=request.post_data_buffer or b"",
                  content_type=h.get("content-type", ""), **extra)
    nuovi = dict(r.cookies)
    for _ in range(5):
        if r.status_code not in (301, 302, 303) or not r.get("Location"):
            break
        r = c.get(urlsplit(urljoin(request.url, r["Location"])).path)
        nuovi.update(r.cookies)
    intestazioni = {k: v for k, v in r.headers.items() if k.lower() != "location"}
    if nuovi:
        intestazioni["set-cookie"] = "\n".join(m.OutputString() for m in nuovi.values())
    corpo = b"".join(r.streaming_content) if r.streaming else r.content
    route.fulfill(status=r.status_code, headers=intestazioni, body=corpo)


@pytest.fixture
def browser(db):
    os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")  # ORM del test accanto al loop di Playwright
    _CONNESSIONE["default"] = connections["default"]
    with sync_api.sync_playwright() as p:
        _stessa_connessione()
        b = _lancia(p)
        yield b
        b.close()


@pytest.mark.parametrize("schermo", sorted(SCHERMI))
def test_classificazione_e_zip_nel_browser(base, browser, schermo, settings):  # noqa: F811
    from aco.pratiche.models import Interpretazione, Pratica
    from aco.risposte import interpreta
    from aco.web.utenti import crea_account

    settings.ALLOWED_HOSTS = ["aco.test"]
    crea_account(base.u.email, PW)
    p = _in_attesa(base)
    m = _risposta(p, DINIEGO)
    interpreta.interpreta(m)
    ctx = browser.new_context(locale="it-IT", accept_downloads=True, **SCHERMI[schermo])
    pg = ctx.new_page()
    pg.route("**/*", _servi)
    pg.goto(f"{BASE}/accesso/")
    _axe(pg, "accesso")
    pg.fill("input[name=username]", base.u.email)
    pg.fill("input[name=password]", PW)
    pg.locator("form button, form [type=submit]").last.click()
    pg.wait_for_load_state()
    assert pg.locator("input[name=password]").count() == 0, "accesso non riuscito"
    for url, nome in ((f"/io/pratiche/{p.codice}/", "pratica"), ("/io/revisioni/", "revisioni"),
                      (f"/io/revisioni/{m.id}/", "revisione")):
        pg.goto(BASE + url)
        assert pg.locator("h1").count() == 1, nome
        _axe(pg, nome)
    # classificazione manuale con la tastiera e le etichette, come una persona
    pg.get_by_label("Classificazione").select_option("diniego")
    pg.get_by_text("richiesta massiva", exact=True).click()  # Bootstrap Italia disegna la casella sull'etichetta
    assert pg.get_by_label("richiesta massiva").is_checked()
    pg.get_by_role("button", name="Conferma").click()
    pg.wait_for_load_state()
    assert "Classificazione registrata" in pg.content()
    p.refresh_from_db()
    assert p.stato == "riesame_da_decidere" and p.esito_parziale == "diniego_irragionevolezza"
    assert Interpretazione.objects.filter(messaggio=m, autore__isnull=False).exists()
    pg.goto(f"{BASE}/io/pratiche/{p.codice}/")
    with pg.expect_download() as dl:
        pg.get_by_role("button", name="Scarica lo ZIP della pratica").click()
    assert dl.value.suggested_filename == f"{p.codice}.zip"
    assert Pratica.objects.get(id=p.id).stato == "riesame_da_decidere"
    ctx.close()


PAGINE = ("/", "/io/pratiche/", "/io/pratiche/nuova/", "/io/campagne/", "/io/campagne/nuova/", "/io/revisioni/",
          "/io/estrazioni/", "/io/pubblicazione/", "/io/impostazioni/")


@pytest.mark.parametrize("schermo", sorted(SCHERMI))
def test_accessibilita_di_base_delle_pagine(base, browser, schermo, settings):  # noqa: F811
    from aco.web.utenti import crea_account

    settings.ALLOWED_HOSTS = ["aco.test"]
    crea_account(base.u.email, PW)
    _in_attesa(base)
    ctx = browser.new_context(locale="it-IT", **SCHERMI[schermo])
    pg = ctx.new_page()
    pg.route("**/*", _servi)
    pg.goto(f"{BASE}/accesso/")
    pg.fill("input[name=username]", base.u.email)
    pg.fill("input[name=password]", PW)
    pg.locator("form button, form [type=submit]").last.click()
    pg.wait_for_load_state()
    for url in PAGINE:
        pg.goto(BASE + url)
        assert pg.locator("h1").count() == 1, url
        _axe(pg, url)
    ctx.close()


@pytest.mark.parametrize("schermo", sorted(SCHERMI))
def test_scambi_della_pratica_accessibili(base, browser, schermo, settings, monkeypatch):  # noqa: F811
    """08 § 8.3 (D-32): conversazione, allegati ad albero e schede dei file senza violazioni gravi di axe-core;
    i riquadri ripiegati si aprono con la tastiera; nessuna traccia delle firme digitali."""
    import llm_finto
    from aco.risposte import descrivi
    from aco.web.utenti import crea_account
    from test_scambi import _pratica, _risposta_complessa, _uscita

    llm_finto.installa(monkeypatch, settings)
    settings.ALLOWED_HOSTS = ["aco.test"]
    crea_account(base.u.email, PW)
    p = _pratica(base)
    _uscita(p)
    m = _risposta_complessa(p)
    descrivi.descrivi_messaggio(m)
    ctx = browser.new_context(locale="it-IT", accept_downloads=True, **SCHERMI[schermo])
    pg = ctx.new_page()
    pg.route("**/*", _servi)
    pg.goto(f"{BASE}/accesso/")
    pg.fill("input[name=username]", base.u.email)
    pg.fill("input[name=password]", PW)
    pg.locator("form button, form [type=submit]").last.click()
    pg.wait_for_load_state()
    pg.goto(f"{BASE}/io/pratiche/{p.codice}/")
    assert pg.locator("h1").count() == 1 and pg.get_by_role("heading", name="Scambi con l'ente").count() == 1
    assert pg.locator("article").count() == 2
    _axe(pg, "scambi")
    testo = pg.inner_text("body")
    for parola in ("p7m", "p7s", "smime", "daticert", "postacert", "S/MIME"):
        assert parola not in testo, parola
    # tastiera: il riquadro della citazione si apre con Invio, come farebbe una persona
    citazione = pg.locator("summary", has_text="Mostra il messaggio citato").first
    citazione.focus()
    pg.keyboard.press("Enter")
    assert citazione.evaluate("s => s.parentElement.open")
    for s in pg.locator("details").all():  # tutto aperto: axe controlla anche schede, anteprime e moduli
        s.evaluate("d => d.open = true")
    _axe(pg, "scambi aperti")
    with pg.expect_download() as dl:
        pg.get_by_role("link", name="contratto.pdf").click()
    assert dl.value.suggested_filename == "contratto.pdf"
    ctx.close()
