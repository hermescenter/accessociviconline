# SPDX-License-Identifier: AGPL-3.0-or-later
"""Variabili comuni dei template: modalità, link al sorgente (PUB-R10), foglio di stile, voci di navigazione con i
contatori dell'utente (OPS-R30, #29)."""
import hashlib
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.utils.functional import SimpleLazyObject

SORGENTE = "https://github.com/hermescenter/accessociviconline"
VERSIONE_BI = "2.18.3"
CSS_LOCALE = f"/static/bootstrap-italia/css/bootstrap-italia.min.css?v={VERSIONE_BI}"

# sezione della navigazione per ogni vista (url_name): la voce attiva ha aria-current="page"
SEZIONI = {
    "cruscotto": "cruscotto",
    "pratiche": "pratiche", "pratica": "pratiche", "pratica_nuova": "pratiche", "esporta": "pratiche",
    "campagne": "campagne", "campagna": "campagne", "campagna_nuova": "campagne",
    "categorie": "categorie", "categoria": "categorie",
    "revisioni": "revisioni", "revisione": "revisioni", "revisione_altra": "revisioni", "estrazioni": "revisioni",
    "estrazione": "revisioni", "pubblicazione": "revisioni", "pubblicazione_documento": "revisioni",
    "impostazioni": "impostazioni", "guidata": "impostazioni",
}
# nomi di meta tag di verifica accettati da config.toml (08 PUB-R70): niente altro finisce nella <head>
VERIFICHE = ("google-site-verification", "msvalidate.01", "yandex-verification", "p:domain_verify",
             "facebook-domain-verification", "baidu-site-verification", "seznam-wmt", "naver-site-verification")


def _contatori(request):
    """Numeri accanto alle voci del menu: calcolati solo se un template li usa (oggetto pigro)."""
    from aco.api import letture as L
    from aco.web.utenti import utente

    u = utente(request)
    if u is None:
        return {}
    pratiche = L._ambito_pratiche(u)
    return {"pratiche": pratiche.count(), "campagne": L.campagne_private(u).count(),
            "revisioni": L.revisioni(u).count(),
            "aperte": pratiche.exclude(stato__in=("chiusa", "annullata")).count()}


@lru_cache(maxsize=1)
def versione_css() -> str:
    """Impronta del foglio di stile di ACO nell'URL: dopo un aggiornamento il browser non usa la copia vecchia."""
    return hashlib.sha256((Path(__file__).parent / "static/aco/aco.css").read_bytes()).hexdigest()[:10]


def comune(request):
    from aco.web import indicizzazione

    nome = getattr(getattr(request, "resolver_match", None), "url_name", None) or ""
    autenticato = getattr(getattr(request, "user", None), "is_authenticated", False)
    return {"modalita": settings.CONF.modalita, "sorgente": SORGENTE,
            "css_url": getattr(settings.CONF, "css_url", "") or CSS_LOCALE, "versione_bi": VERSIONE_BI, "versione_css": versione_css(),
            "server": settings.CONF.modalita == "server", "demo": getattr(settings.CONF, "demo", False),
            "sezione": SEZIONI.get(nome, ""),
            "meta": indicizzazione.meta_predefiniti(request, nome),
            "verifiche_motori": {k: v for k, v in (getattr(settings.CONF, "verifiche_motori", None) or {}).items()
                                 if k in VERIFICHE and v} if settings.CONF.modalita == "server" else {},
            "contatori": SimpleLazyObject(lambda: _contatori(request)) if autenticato else {}}
