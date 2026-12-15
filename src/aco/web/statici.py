# SPDX-License-Identifier: AGPL-3.0-or-later
"""File statici dell'interfaccia (Bootstrap Italia, CSS e logo di ACO) serviti dalla piattaforma stessa: nessun CDN,
l'IP dei visitatori non va a terzi (08 PUB-R09, #29). Pochi file piccoli, versionati nell'URL: cache di una settimana."""
import mimetypes
from pathlib import Path

from django.http import Http404, HttpResponse

CARTELLA = (Path(__file__).parent / "static").resolve()
TIPI = {".woff2": "font/woff2", ".svg": "image/svg+xml", ".css": "text/css", ".js": "text/javascript"}


def statico(request, percorso):
    f = (CARTELLA / percorso).resolve()
    if not f.is_relative_to(CARTELLA) or not f.is_file():  # niente ../ fuori dalla cartella
        raise Http404
    tipo = TIPI.get(f.suffix) or mimetypes.guess_type(f.name)[0] or "application/octet-stream"
    r = HttpResponse(f.read_bytes(), content_type=tipo + ("; charset=utf-8" if tipo.startswith("text/") else ""))
    r["Cache-Control"] = "public, max-age=604800"
    r["X-Content-Type-Options"] = "nosniff"
    return r
