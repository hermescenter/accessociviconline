# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pagine pubbliche (08 § 3, § 4): campagne pubbliche, pratica, registro pubblico.

Esistono solo in modalità server (PUB-R60): in locale rispondono 404. Ciò che è privato risponde 404, non 403
(PUB-R02). I dati vengono dalle stesse letture dell'API pubblica (``aco.api.letture``), già oscurate.
"""
from functools import wraps

from django.conf import settings
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import render

from aco.api import letture as L
from aco.core.models import Evento


def solo_server(vista):
    @wraps(vista)
    def avvolta(request, *a, **k):
        # 16 DEMO-R10: nell'istanza demo (che ascolta su 127.0.0.1) le pagine pubbliche si vedono anche in locale
        if settings.CONF.modalita != "server" and not getattr(settings.CONF, "demo", False):
            raise Http404
        try:
            return vista(request, *a, **k)
        except L.NonTrovato:
            raise Http404
    return avvolta


@solo_server
def campagne(request):
    return render(request, "web/pubblico/campagne.html", {"campagne": L.campagne_pubbliche()})


@solo_server
def campagna(request, codice):
    c = L.campagna_pubblica(codice)
    pratiche = Paginator(L.pratiche_pubbliche(codice, stato=request.GET.get("stato") or None), 50)
    from aco.risposte import kpi

    return render(request, "web/pubblico/campagna.html", {
        "c": L.campagna(c), "stat": L.statistiche(codice), "pagina": pratiche.get_page(request.GET.get("pagina")),
        "kpi": kpi.kpi_campagna(c, solo_pubblici=True)})


@solo_server
def pratica(request, codice):
    from aco.risposte import pubblica

    p = L.pratica_pubblica_per_codice(codice)
    return render(request, "web/pubblico/pratica.html", {
        "p": L.pratica_pubblica(p), "documenti": pubblica.pubblici(p),
        "eventi": [L.evento(e) for e in Evento.objects.filter(pratica_id=p.id, pubblico=True).order_by("id")]})


@solo_server
def documento(request, codice, did):
    """Copia oscurata di un documento ricevuto, pubblicata dopo la revisione umana (15, ANO-R02, R28): mai
    l'originale; nome rinominato; scaricamento senza esecuzione nell'origine dell'applicazione."""
    from aco.pratiche.models import DocumentoRicevuto
    from aco.web.viste import _file_oscurato

    p = L.pratica_pubblica_per_codice(codice)
    d = DocumentoRicevuto.objects.filter(id=did, pratica=p, pubblico=True,
                                         oscuramento__in=("fatto", "non_serve")).first()
    if d is None or not d.blob_oscurato_id:
        raise Http404
    return _file_oscurato(d)


@solo_server
def registro(request):
    q = L.registro_pubblico(int(request.GET.get("dopo") or 0) if (request.GET.get("dopo") or "0").isdigit() else 0)
    pagina = Paginator(q, 100).get_page(request.GET.get("pagina"))
    return render(request, "web/pubblico/registro.html", {"pagina": pagina,
                                                          "eventi": [L.evento(e) for e in pagina]})
