# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fascia «DEMO» e noindex per l'istanza dimostrativa (16 DEMO-R08), senza toccare i template.

Attivo solo con ``demo = true`` nel config.toml (lo scrive ``aco demo crea``): ogni pagina HTML riceve, subito dopo
``<body…>``, una fascia evidente e, nella ``<head>``, ``<meta name="robots" content="noindex, nofollow">``; ogni
risposta (anche API, PDF, file) ha l'intestazione ``X-Robots-Tag: noindex, nofollow``.
"""
import re

FASCIA = ('<div role="alert" id="fascia-demo" style="background:#b00020;color:#fff;padding:.6rem 1rem;'
          'font-weight:700;text-align:center;font-size:1rem;position:sticky;top:0;z-index:10000">'
          'DEMO — dati inventati, nessuna PEC reale. Enti e CIG sono reali, le risposte degli enti sono inventate '
          'e non descrivono il loro comportamento. <a href="https://hermescenter.github.io/accessociviconline/demo.html" '
          'style="color:#fff;text-decoration:underline">Che cos\'è questa istanza</a></div>')
META = '<meta name="robots" content="noindex, nofollow">'
_BODY = re.compile(rb"<body[^>]*>", re.I)


class FasciaDemo:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        r = self.get_response(request)
        r["X-Robots-Tag"] = "noindex, nofollow"
        if "text/html" not in r.get("Content-Type", "") or getattr(r, "streaming", False):
            return r
        corpo = r.content
        m = _BODY.search(corpo)
        if m:
            corpo = corpo[:m.end()] + FASCIA.encode() + corpo[m.end():]
        corpo = re.sub(rb"</head>", META.encode() + b"</head>", corpo, count=1, flags=re.I)
        r.content = corpo
        if r.has_header("Content-Length"):
            r["Content-Length"] = str(len(corpo))
        return r
