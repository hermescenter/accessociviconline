# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pagine pubbliche (08 § 3, § 4): campagne pubbliche, pratica, ente, documento, registro pubblico.

Esistono solo in modalità server (PUB-R60): in locale rispondono 404. Ciò che è privato risponde 404, non 403
(PUB-R02). I dati vengono dalle stesse letture dell'API pubblica (``aco.api.letture``), già oscurate.
Ogni pagina porta titolo, descrizione, anteprima e JSON-LD (PUB-R63..R72, #30); si indicizza solo fuori dalla demo.
"""
from functools import wraps

from django.conf import settings
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse

from aco.api import letture as L
from aco.core.models import Evento
from aco.web import indicizzazione as I
from aco.web.templatetags.aco_ui import etichetta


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


POSITIVI = ("accolta", "accolta_link", "parziale")


@solo_server
def campagne(request):
    q = L.campagne_pubbliche()
    url = reverse("web:pub_campagne")
    elenco = {"@type": "ItemList", "itemListElement": [
        {"@type": "ListItem", "position": i, "url": I.assoluto(request, reverse("web:pub_campagna", args=[c.codice])),
         "name": c.titolo} for i, c in enumerate(q[:100], start=1)]}
    meta = I.meta(request, titolo="Campagne pubbliche",
                  descrizione="Campagne di richieste di accesso civico (FOIA) agli enti pubblici: richieste, stati, "
                              "esiti e documenti ottenuti, consultabili da tutti. I dati del richiedente non sono "
                              "mai pubblici.", immagine="/og/campagne.png", indicizza=I.indicizza_dati(),
                  ld=[{"@type": "CollectionPage", "@id": I.assoluto(request, url), "name": "Campagne pubbliche",
                       "url": I.assoluto(request, url), "inLanguage": "it-IT", "mainEntity": elenco},
                      I.briciole(request, ("Campagne pubbliche", url))])
    return render(request, "web/pubblico/campagne.html", {"campagne": q, "meta": meta})


@solo_server
def campagna(request, codice):
    c = L.campagna_pubblica(codice)
    pratiche = Paginator(L.pratiche_pubbliche(codice, stato=request.GET.get("stato") or None), 50)
    from aco.risposte import kpi

    stat = L.statistiche(codice)
    url = reverse("web:pub_campagna", args=[codice])
    positivi = sum(n for k, n in stat["per_esito"].items() if k in POSITIVI)
    documenti = I._documenti_campagna(c)
    descr = (c.descrizione or "").strip() or f"Campagna di richieste di accesso civico: {c.titolo}."
    riassunto = (f"{stat['pratiche']} richieste di accesso civico, {sum(stat['per_esito'].values())} con esito, "
                 f"{positivi} accolte in tutto o in parte, {documenti} documenti pubblicati.")
    api = I.assoluto(request, f"/api/v1/pub/campagne/{codice}")
    ld = {"@type": "Dataset", "@id": I.assoluto(request, url), "name": c.titolo, "url": I.assoluto(request, url),
          "description": f"{descr} {riassunto}"[:5000], "inLanguage": "it-IT", "isAccessibleForFree": True,
          "creator": {"@id": I.SITO_PROGETTO + "#hermes"}, "includedInDataCatalog": {
              "@type": "DataCatalog", "name": "Campagne pubbliche di Accesso Civico Online",
              "url": I.assoluto(request, reverse("web:pub_campagne"))},
          "keywords": ["accesso civico", "FOIA", "trasparenza", "pubblica amministrazione", "PEC"],
          "variableMeasured": ["stato della richiesta", "esito", "documenti pubblicati"],
          "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": u}
                           for u in (api, api + "/pratiche", api + "/statistiche", api + "/kpi")]}
    if c.creata_il:
        ld["dateCreated"] = c.creata_il.isoformat()
    if c.approvata_il:
        ld["datePublished"] = c.approvata_il.isoformat()
    meta = I.meta(request, titolo=c.titolo, descrizione=f"{descr} {riassunto}", immagine=f"/og/campagna/{codice}.png",
                  indicizza=I.indicizza_dati() and not request.GET.get("stato"),
                  ld=[ld, I.briciole(request, ("Campagne pubbliche", reverse("web:pub_campagne")), (c.titolo, url))])
    return render(request, "web/pubblico/campagna.html", {
        "c": L.campagna(c), "stat": stat, "pagina": pratiche.get_page(request.GET.get("pagina")),
        "kpi": kpi.kpi_campagna(c, solo_pubblici=True), "meta": meta, "documenti_n": documenti, "positivi": positivi})


def _pratica_ld(request, p, documenti) -> dict:
    url = I.assoluto(request, reverse("web:pub_pratica", args=[p.codice]))
    ld = {"@type": "CreativeWork", "@id": url, "url": url, "inLanguage": "it-IT",
          "name": f"Richiesta di accesso civico a {p.ente.denominazione}",
          "description": _pratica_descrizione(p, len(documenti)), "identifier": p.codice,
          "genre": "Richiesta di accesso civico generalizzato (FOIA)",
          "about": I.ente_ld(request, p.ente),
          "isPartOf": {"@type": "Dataset", "@id": I.assoluto(request, reverse("web:pub_campagna",
                                                                                 args=[p.campagna.codice])),
                       "name": p.campagna.titolo},
          "creativeWorkStatus": etichetta(p.stato, "pratica"),
          "hasPart": [{"@id": I.assoluto(request, reverse("web:pub_documento_scheda", args=[p.codice, d.id]))}
                      for d in documenti]}
    for campo, chiave in (("creata_il", "dateCreated"), ("data_consegna", "datePublished"),
                          ("chiusa_il", "dateModified")):
        if getattr(p, campo, None):
            ld[chiave] = getattr(p, campo).isoformat()
    return ld


def _pratica_descrizione(p, n_documenti: int) -> str:
    esito = f", esito: {etichetta(p.esito, 'esito').lower()}" if p.esito else ""
    return (f"Richiesta di accesso civico (FOIA) a {p.ente.denominazione}, campagna «{p.campagna.titolo}». "
            f"Stato: {etichetta(p.stato, 'pratica').lower()}{esito}. "
            + (f"{n_documenti} documenti ottenuti, pubblicati con i dati personali oscurati." if n_documenti
               else "Cronologia pubblica con date di invio, consegna e risposta."))


def _documenti(p):
    from aco.risposte import pubblica

    return [d for d in pubblica.pubblici(p) if d.blob_oscurato_id]


@solo_server
def pratica(request, codice):
    p = L.pratica_pubblica_per_codice(codice)
    documenti = _documenti(p)
    url_c = reverse("web:pub_campagna", args=[p.campagna.codice])
    meta = I.meta(request, titolo=f"{p.ente.denominazione} · richiesta {p.codice}",
                  descrizione=_pratica_descrizione(p, len(documenti)), immagine=f"/og/pratica/{p.codice}.png",
                  tipo="article", indicizza=I.indicizza_dati(),
                  ld=[_pratica_ld(request, p, documenti),
                      I.briciole(request, ("Campagne pubbliche", reverse("web:pub_campagne")),
                                 (p.campagna.titolo, url_c), (p.codice, reverse("web:pub_pratica", args=[p.codice])))])
    return render(request, "web/pubblico/pratica.html", {
        "p": L.pratica_pubblica(p), "documenti": documenti, "campagna_titolo": p.campagna.titolo, "meta": meta,
        "eventi": [L.evento(e) for e in Evento.objects.filter(pratica_id=p.id, pubblico=True).order_by("id")]})


@solo_server
def ente(request, codice_ipa):
    from django.db.models import Count

    e, pratiche = I.ente_pubblico(codice_ipa)
    url = reverse("web:pub_ente", args=[e.codice_ipa])
    pagina = Paginator(pratiche, 50).get_page(request.GET.get("pagina"))
    per_esito = {x["esito"]: x["n"] for x in pratiche.exclude(esito__isnull=True).values("esito")
                 .annotate(n=Count("id")).order_by("-n")}
    n, con_esito = pratiche.count(), sum(per_esito.values())
    luogo = ", ".join(x for x in (e.provincia, e.regione) if x)
    descr = (f"{e.denominazione}{f' ({luogo})' if luogo else ''}, codice IPA {e.codice_ipa}: {n} richieste di accesso "
             f"civico pubbliche, {con_esito} con esito, "
             f"{sum(v for k, v in per_esito.items() if k in POSITIVI)} accolte in tutto o in parte.")
    org = I.ente_ld(request, e)
    org.update(url=I.assoluto(request, url), description=descr)
    meta = I.meta(request, titolo=e.denominazione, descrizione=descr, immagine=f"/og/ente/{e.codice_ipa}.png",
                  indicizza=I.indicizza_dati(),
                  ld=[{"@type": "ProfilePage", "@id": I.assoluto(request, url) + "#pagina", "url": I.assoluto(request, url),
                       "name": e.denominazione, "inLanguage": "it-IT", "mainEntity": {"@id": org["@id"]}}, org,
                      I.briciole(request, ("Campagne pubbliche", reverse("web:pub_campagne")), (e.denominazione, url))])
    return render(request, "web/pubblico/ente.html", {
        "e": e, "pagina": pagina, "n": n, "con_esito": con_esito, "per_esito": per_esito, "meta": meta,
        "luogo": luogo})


@solo_server
def documento(request, codice, did):
    """Copia oscurata di un documento ricevuto, pubblicata dopo la revisione umana (15, ANO-R02, R28): mai
    l'originale; nome rinominato; scaricamento senza esecuzione nell'origine dell'applicazione."""
    from aco.web.viste import _file_oscurato

    d = I.documento_pubblico(codice, did)
    if d is None:
        raise Http404
    r = _file_oscurato(d)
    if not I.indicizza_dati():
        r["X-Robots-Tag"] = "noindex, nofollow"
    return r


@solo_server
def documento_scheda(request, codice, did):
    """Scheda del documento pubblicato: che cos'è, da quale ente e richiesta viene, come scaricarlo (PUB-R67)."""
    d = I.documento_pubblico(codice, did)
    if d is None:
        raise Http404
    p = d.pratica
    url = reverse("web:pub_documento_scheda", args=[p.codice, d.id])
    file = reverse("web:pub_documento", args=[p.codice, d.id])
    nome = d.nome_file or f"documento-{d.id}"
    formato = "application/pdf" if nome.endswith(".pdf") else "text/plain"
    descr = (f"Documento ottenuto da {p.ente.denominazione} con la richiesta di accesso civico {p.codice} "
             f"(campagna «{p.campagna.titolo}»), pubblicato in copia con i dati personali oscurati dopo una "
             f"revisione umana.")
    ld = {"@type": "DigitalDocument", "@id": I.assoluto(request, url), "url": I.assoluto(request, url), "name": nome,
          "description": descr, "encodingFormat": formato, "contentUrl": I.assoluto(request, file),
          "contentSize": f"{d.blob_oscurato.byte} B", "inLanguage": "it-IT",
          "identifier": {"@type": "PropertyValue", "propertyID": "sha256", "value": d.blob_oscurato_id}, "author": {"@id": I.ente_ld(request, p.ente)["@id"],
                                                    "@type": "GovernmentOrganization", "name": p.ente.denominazione},
          "isPartOf": {"@id": I.assoluto(request, reverse("web:pub_pratica", args=[p.codice]))}}
    if d.revisionato_il:
        ld["datePublished"] = d.revisionato_il.isoformat()
    meta = I.meta(request, titolo=f"{nome} · {p.ente.denominazione}", descrizione=descr, tipo="article",
                  immagine=f"/og/documento/{p.codice}/{d.id}.png", indicizza=I.indicizza_dati(),
                  ld=[ld, I.briciole(request, ("Campagne pubbliche", reverse("web:pub_campagne")),
                                     (p.campagna.titolo, reverse("web:pub_campagna", args=[p.campagna.codice])),
                                     (p.codice, reverse("web:pub_pratica", args=[p.codice])), (nome, url))])
    return render(request, "web/pubblico/documento.html", {"d": d, "p": p, "nome": nome, "formato": formato,
                                                           "file": file, "meta": meta})


@solo_server
def registro(request):
    q = L.registro_pubblico(int(request.GET.get("dopo") or 0) if (request.GET.get("dopo") or "0").isdigit() else 0)
    pagina = Paginator(q, 100).get_page(request.GET.get("pagina"))
    url = reverse("web:pub_registro")
    meta = I.meta(request, titolo="Registro pubblico",
                  descrizione="Eventi delle campagne pubbliche di accesso civico in ordine, con la catena di hash e "
                              "l'ancora giornaliera dell'audit: chi li conserva può verificare che non vengano "
                              "riscritti.", indicizza=I.indicizza_dati() and not request.GET.get("dopo"),
                  ld=[{"@type": "Dataset", "@id": I.assoluto(request, url), "name": "Registro pubblico degli eventi",
                       "url": I.assoluto(request, url), "inLanguage": "it-IT", "isAccessibleForFree": True,
                       "description": "Eventi pubblici delle campagne con hash concatenati.",
                       "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json",
                                         "contentUrl": I.assoluto(request, "/api/v1/pub/registro")}]},
                      I.briciole(request, ("Registro pubblico", url))])
    return render(request, "web/pubblico/registro.html", {"pagina": pagina, "meta": meta,
                                                          "eventi": [L.evento(e) for e in pagina]})
