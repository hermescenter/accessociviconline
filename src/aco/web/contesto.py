# SPDX-License-Identifier: AGPL-3.0-or-later
"""Variabili comuni dei template: modalità, link al sorgente (PUB-R10), foglio di stile."""
from django.conf import settings

SORGENTE = "https://github.com/hermescenter/accessociviconline"
# Bootstrap Italia da CDN come il sito del progetto; ACO_CSS_URL per servirlo in locale (PUB-R09)
CSS_PREDEFINITO = "https://cdn.jsdelivr.net/npm/bootstrap-italia@2.8.8/dist/css/bootstrap-italia.min.css"


def comune(request):
    return {"modalita": settings.CONF.modalita, "sorgente": SORGENTE,
            "css_url": getattr(settings.CONF, "css_url", "") or CSS_PREDEFINITO,
            "server": settings.CONF.modalita == "server", "demo": getattr(settings.CONF, "demo", False)}
