# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fascia «DEMO» e noindex per l'istanza dimostrativa (16 DEMO-R08), senza toccare i template.

Attivo solo con ``demo = true`` nel config.toml (lo scrive ``aco demo crea``): ogni pagina HTML riceve, subito dopo
``<body…>``, una fascia evidente; ogni risposta (anche API, PDF, file) ha l'intestazione
``X-Robots-Tag: noindex, nofollow`` e, se la pagina non ne ha già uno, il ``<meta name="robots">`` noindex.

Eccezioni (DEMO-R14, #30): la pagina d'accesso, che presenta la piattaforma, e i file che servono a motori e
anteprime (robots.txt, sitemap, llms.txt, immagini /og/, statici, manifest). I dati inventati restano noindex: lo
decidono anche i template (``meta.robots``), che in demo non chiedono mai l'indicizzazione dei dati.
"""
import re

FASCIA = ('<div role="note" id="fascia-demo" style="background:#fff1d9;color:#5c3500;border-bottom:1px solid #f0d19c;'
          'padding:.45rem 1rem;font-weight:600;text-align:center;font-size:.92rem;font-family:Titillium Web,system-ui,'
          'sans-serif">'
          'DEMO — dati inventati, nessuna PEC reale. Enti e CIG sono reali, le risposte degli enti sono inventate '
          'e non descrivono il loro comportamento. <a href="https://accessociviconline.it/demo.html" '
          'style="color:#5c3500;text-decoration:underline">Che cos\'è questa istanza</a></div>')
META = '<meta name="robots" content="noindex, nofollow">'
_BODY = re.compile(rb"<body[^>]*>", re.I)
_ROBOTS = re.compile(rb'<meta name="robots"', re.I)
INDICIZZABILI = ("/accesso/", "/robots.txt", "/sitemap.xml", "/sitemap-pagine.xml", "/llms.txt",
                 "/manifest.webmanifest")
PREFISSI_LIBERI = ("/og/", "/static/")


def indicizzabile(percorso: str) -> bool:
    return percorso in INDICIZZABILI or percorso.startswith(PREFISSI_LIBERI)


class FasciaDemo:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        r = self.get_response(request)
        libero = indicizzabile(request.path)
        if not libero:
            r["X-Robots-Tag"] = "noindex, nofollow"
        if "text/html" not in r.get("Content-Type", "") or getattr(r, "streaming", False):
            return r
        corpo = r.content
        m = _BODY.search(corpo)
        if m:
            corpo = corpo[:m.end()] + FASCIA.encode() + corpo[m.end():]
        if not libero and not _ROBOTS.search(corpo):
            corpo = re.sub(rb"</head>", META.encode() + b"</head>", corpo, count=1, flags=re.I)
        r.content = corpo
        if r.has_header("Content-Length"):
            r["Content-Length"] = str(len(corpo))
        return r


UTENTE_DEMO = "demo@demo.invalid"


def entra_demo(request):
    """16 DEMO-R13 (#27): «Entra nella demo» senza scrivere le credenziali. Solo nell'istanza demo, solo POST con
    CSRF, sempre e solo come utente demo (mai l'amministratore); altrimenti 404."""
    from django.conf import settings
    from django.contrib.auth import get_user_model, login
    from django.http import Http404, HttpResponseNotAllowed
    from django.shortcuts import redirect

    if not getattr(settings.CONF, "demo", False):
        raise Http404
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    u = get_user_model().objects.filter(username=UTENTE_DEMO, is_active=True, is_staff=False,
                                        is_superuser=False).first()
    if u is None:
        raise Http404
    login(request, u, backend="django.contrib.auth.backends.ModelBackend")
    return redirect("web:cruscotto")
