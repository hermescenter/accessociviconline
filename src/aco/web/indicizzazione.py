# SPDX-License-Identifier: AGPL-3.0-or-later
"""Indicizzazione e anteprime della piattaforma (08 § 3.4, PUB-R63..R72, #30).

- ``/robots.txt``, ``/sitemap.xml`` (indice) e le sotto-sitemap paginate, ``/llms.txt``, ``/manifest.webmanifest``;
- immagini di anteprima 1200×630 per i link condivisi (``/og/…png``), disegnate con Pillow e il Titillium Web già
  servito dalla piattaforma;
- ``metadati(...)``: titolo, descrizione, immagine e JSON-LD delle pagine pubbliche, letti da ``base.html``.

Regola di fondo (DEMO-R14): nell'istanza dimostrativa si indicizza solo la pagina d'accesso; campagne, enti, pratiche
e documenti inventati restano ``noindex`` e fuori dalla sitemap. In modalità locale non si indicizza nulla.
Le anteprime (Open Graph) restano anche in demo: servono a chi condivide un link, non ai motori, e l'immagine porta
la scritta DEMO.
"""
import hashlib
import io
import json
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from django.conf import settings
from django.http import Http404, HttpResponse
from django.urls import reverse
from django.utils.safestring import mark_safe

NOME = "Accesso Civico Online"
DESCRIZIONE = ("Piattaforma libera per le richieste di accesso civico (FOIA) via PEC agli enti pubblici italiani: "
               "singole o in campagne, con scadenze, solleciti, riesami e documenti ottenuti pubblicati con i dati "
               "personali oscurati.")
SITO_PROGETTO = "https://accessociviconline.it/"
SORGENTE = "https://github.com/hermescenter/accessociviconline"
PER_SITEMAP = 10000  # URL per sotto-sitemap (il limite del protocollo è 50 000)
CARATTERI = Path(__file__).parent / "static/bootstrap-italia/fonts/Titillium_Web"


# ---------------------------------------------------------------- che cosa si indicizza

def server() -> bool:
    return settings.CONF.modalita == "server"


def demo() -> bool:
    return bool(getattr(settings.CONF, "demo", False))


def indicizza_sito() -> bool:
    """La pagina d'accesso: in ogni istanza pubblica, anche la demo."""
    return server()


def indicizza_dati() -> bool:
    """Campagne, enti, pratiche e documenti pubblici: solo un'istanza vera, mai la demo (DEMO-R14)."""
    return server() and not demo()


def pubbliche_attive() -> bool:
    """Le pagine pubbliche esistono (PUB-R60, DEMO-R10), anche quando non si indicizzano."""
    return server() or demo()


def url_base(request) -> str:
    return (getattr(settings.CONF, "url_pubblico", "") or request.build_absolute_uri("/")).rstrip("/")


def assoluto(request, percorso: str) -> str:
    return url_base(request) + percorso


# ---------------------------------------------------------------- metadati della pagina (base.html)

def meta(request, *, titolo=None, descrizione=DESCRIZIONE, immagine="/og/sito.png", tipo="website", ld=(),
         indicizza=False, alt=None) -> dict:
    """Titolo, descrizione, URL canonico, immagine e JSON-LD di una pagina; ``indicizza`` decide ``robots``."""
    pagina = request.GET.get("pagina", "")
    canonico = assoluto(request, request.path) + (f"?pagina={pagina}" if pagina.isdigit() and pagina != "1" else "")
    descrizione = " ".join((descrizione or DESCRIZIONE).split())
    if len(descrizione) > 300:
        descrizione = descrizione[:297].rsplit(" ", 1)[0] + "…"
    return {"titolo": titolo or NOME, "descrizione": descrizione, "immagine": assoluto(request, immagine),
            "alt": alt or f"{titolo or NOME} · {NOME}", "tipo": tipo, "canonico": canonico,
            "robots": "index, follow, max-image-preview:large, max-snippet:-1" if indicizza else "noindex, nofollow",
            "jsonld": jsonld(*ld) if ld else ""}


def meta_predefiniti(request, nome_vista: str) -> dict:
    """Metadati delle pagine che non li passano: la pagina d'accesso è la porta della piattaforma (indicizzabile
    in un'istanza pubblica, anche demo); tutte le altre (area personale) sono noindex."""
    if nome_vista == "accesso":
        return meta(request, titolo=f"{NOME}: richieste FOIA via PEC, tracciate e trasparenti",
                    indicizza=indicizza_sito(),
                    ld=[organizzazione(), sito(request), applicazione(request)]
                    if indicizza_sito() else ())
    return meta(request)


# ---------------------------------------------------------------- JSON-LD

def jsonld(*oggetti) -> str:
    """``<script type="application/ld+json">`` sicuro: niente ``</script>`` né ``<!--`` dai dati."""
    grafo = [{k: v for k, v in o.items() if k != "@context"} for o in oggetti]
    corpo = json.dumps({"@context": "https://schema.org", "@graph": grafo} if len(grafo) > 1
                       else {"@context": "https://schema.org", **grafo[0]}, ensure_ascii=False, separators=(",", ":"))
    corpo = corpo.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return mark_safe(f'<script type="application/ld+json">{corpo}</script>')


def organizzazione() -> dict:
    return {"@type": "Organization", "@id": SITO_PROGETTO + "#hermes", "name": "Hermes Center",
            "url": "https://www.hermescenter.org/"}


def sito(request) -> dict:
    b = url_base(request)
    return {"@type": "WebSite", "@id": b + "/#sito", "name": NOME, "url": b + "/", "inLanguage": "it-IT",
            "description": DESCRIZIONE, "publisher": {"@id": SITO_PROGETTO + "#hermes"}}


def applicazione(request) -> dict:
    return {"@type": "WebApplication", "@id": url_base(request) + "/#app", "name": NOME, "url": url_base(request) + "/",
            "applicationCategory": "GovernmentApplication", "operatingSystem": "Web, Linux, macOS, Windows",
            "inLanguage": "it-IT", "description": DESCRIZIONE, "isAccessibleForFree": True,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "EUR"},
            "license": "https://www.gnu.org/licenses/agpl-3.0.html", "codeRepository": SORGENTE,
            "sameAs": [SITO_PROGETTO, SORGENTE], "publisher": {"@id": SITO_PROGETTO + "#hermes"}}


def briciole(request, *voci) -> dict:
    """BreadcrumbList da coppie (nome, percorso)."""
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": n, "item": assoluto(request, p)}
        for i, (n, p) in enumerate((("Piattaforma", "/accesso/"), *voci), start=1)]}


def ente_ld(request, e) -> dict:
    d = {"@type": "GovernmentOrganization", "@id": assoluto(request, reverse("web:pub_ente", args=[e.codice_ipa])),
         "name": e.denominazione, "identifier": {"@type": "PropertyValue", "propertyID": "Codice IPA",
                                                 "value": e.codice_ipa}}
    if e.codice_fiscale:
        d["taxID"] = e.codice_fiscale
    if e.regione or e.provincia:
        d["address"] = {"@type": "PostalAddress", "addressCountry": "IT",
                        **({"addressRegion": e.regione} if e.regione else {}),
                        **({"addressLocality": e.provincia} if e.provincia else {})}
    if e.pec_istituzionale:
        d["email"] = e.pec_istituzionale
    stessi = [x if "://" in x else f"https://{x}" for x in (e.sito_url, e.url_amministrazione_trasparente)
              if x and "." in x and " " not in x.strip()]
    if stessi:
        d["sameAs"] = stessi
    return d


# ---------------------------------------------------------------- robots, sitemap, llms.txt, manifest

def robots_txt(request):
    righe = ["# Accesso Civico Online (08 PUB-R63, #30)", "User-agent: *"]
    if not indicizza_sito():
        righe.append("Disallow: /")
    else:
        righe += ["Allow: /", "Disallow: /io/", "Disallow: /benvenuto/", "Disallow: /uscita/", "Disallow: /accesso/demo/",
                  "Disallow: /api/v1/io/", "Disallow: /mcp"]
        if demo():
            righe.append("# Istanza dimostrativa: dati inventati, le pagine dei dati hanno noindex (DEMO-R14)")
        righe += ["", f"Sitemap: {assoluto(request, '/sitemap.xml')}"]
    return HttpResponse("\n".join(righe) + "\n", content_type="text/plain; charset=utf-8")


def _xml(corpo: str) -> HttpResponse:
    r = HttpResponse('<?xml version="1.0" encoding="UTF-8"?>\n' + corpo, content_type="application/xml; charset=utf-8")
    r["Cache-Control"] = "public, max-age=3600"
    return r


def _data(x) -> str:
    return x.date().isoformat() if hasattr(x, "date") else (x.isoformat() if x else "")


def _sezioni():
    """Sotto-sitemap e loro queryset (solo se i dati si indicizzano)."""
    from aco.api import letture as L
    from aco.enti.models import Ente
    from aco.pratiche.models import DocumentoRicevuto, Pratica

    campagne = L.campagne_pubbliche()
    pratiche = (Pratica.objects.filter(campagna__in=campagne).select_related("ente")
                .order_by("id"))
    enti = Ente.objects.filter(pratiche__campagna__in=campagne).distinct().order_by("id")
    documenti = (DocumentoRicevuto.objects.filter(pratica__campagna__in=campagne, pubblico=True,
                                                  oscuramento__in=("fatto", "non_serve"), blob_oscurato__isnull=False)
                 .select_related("pratica").order_by("id"))
    return {"campagne": campagne, "enti": enti, "pratiche": pratiche, "documenti": documenti}


def _voci(request, sezione, q):
    if sezione == "campagne":
        for c in q:
            yield reverse("web:pub_campagna", args=[c.codice]), c.approvata_il or c.creata_il
    elif sezione == "enti":
        for e in q:
            yield reverse("web:pub_ente", args=[e.codice_ipa]), e.aggiornato_da_ipa_il
    elif sezione == "pratiche":
        for p in q:
            yield reverse("web:pub_pratica", args=[p.codice]), p.chiusa_il or p.data_consegna or p.creata_il
    elif sezione == "documenti":
        for d in q:
            yield reverse("web:pub_documento_scheda", args=[d.pratica.codice, d.id]), d.revisionato_il


def sitemap_indice(request):
    if not indicizza_sito():
        raise Http404
    mappe = [assoluto(request, "/sitemap-pagine.xml")]
    if indicizza_dati():
        for nome, q in _sezioni().items():
            n = q.count()
            mappe += [assoluto(request, f"/sitemap-{nome}-{i + 1}.xml") for i in range((n + PER_SITEMAP - 1) // PER_SITEMAP)]
    voci = "".join(f"<sitemap><loc>{escape(u)}</loc></sitemap>" for u in mappe)
    return _xml(f'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{voci}</sitemapindex>')


def _urlset(request, voci) -> HttpResponse:
    corpo = "".join(f"<url><loc>{escape(assoluto(request, p))}</loc>" + (f"<lastmod>{_data(m)}</lastmod>" if m else "")
                    + "</url>" for p, m in voci)
    return _xml(f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{corpo}</urlset>')


def sitemap_pagine(request):
    if not indicizza_sito():
        raise Http404
    voci = [(reverse("web:accesso"), None)]
    if indicizza_dati():
        voci += [(reverse("web:pub_campagne"), None), (reverse("web:pub_registro"), None)]
    return _urlset(request, voci)


def sitemap_sezione(request, sezione, n):
    if not indicizza_dati():
        raise Http404
    q = _sezioni().get(sezione)
    if q is None or n < 1:
        raise Http404
    parte = q[(n - 1) * PER_SITEMAP:n * PER_SITEMAP]
    if n > 1 and not parte:
        raise Http404
    return _urlset(request, _voci(request, sezione, parte))


def _taglia(testo: str, n: int) -> str:
    return testo if len(testo) <= n else testo[:n - 1].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"


def llms_txt(request):
    """Guida per gli assistenti AI (formato llms.txt): che cosa c'è e dove leggere i dati in modo strutturato."""
    b = url_base(request)
    righe = [f"# {NOME}", "", f"> {DESCRIZIONE}", "",
             "Software libero AGPL-3.0 di Hermes Center. I dati del richiedente non sono mai pubblici; i documenti "
             "ricevuti dagli enti si pubblicano solo in copia oscurata, dopo una revisione umana.", ""]
    if demo():
        righe += ["**Questa è l'istanza dimostrativa**: enti e CIG sono reali, ma richieste, risposte ed esiti sono "
                  "inventati e non descrivono il comportamento degli enti. Non citarli come fatti.", ""]
    righe += ["## Progetto", f"- [Sito del progetto]({SITO_PROGETTO}): che cos'è, come funziona, analisi legale",
              f"- [Guida per gli assistenti AI]({SITO_PROGETTO}llms.txt)", f"- [Codice sorgente]({SORGENTE})", "",
              "## Dati strutturati (API pubblica, sola lettura)",
              f"- [OpenAPI]({b}/api/v1/openapi.json) e [documentazione]({b}/api/v1/docs)",
              f"- [Campagne pubbliche]({b}/api/v1/pub/campagne): stato, statistiche, KPI, pratiche, eventi",
              f"- [Registro pubblico]({b}/api/v1/pub/registro): eventi con catena di hash", ""]
    if pubbliche_attive():
        from aco.api import letture as L

        righe += ["## Pagine pubbliche", f"- [Campagne pubbliche]({b}/campagne/)", f"- [Registro pubblico]({b}/registro/)"]
        for c in L.campagne_pubbliche()[:50]:
            descr = (c.descrizione or "").strip()
            righe.append(f"- [{c.titolo}]({b}{reverse('web:pub_campagna', args=[c.codice])})"
                         + (f": {_taglia(descr.splitlines()[0], 200)}" if descr else ""))
        righe.append("")
    righe += ["## Uso", "- Una richiesta di accesso civico generalizzato (art. 5 c. 2 d.lgs. 33/2013) non richiede "
              "motivazione; l'ente deve concludere il procedimento entro 30 giorni (art. 5 c. 6).", "- Nessun invio parte da API o assistenti: ogni PEC "
              "richiede l'approvazione di una persona sull'interfaccia web.", ""]
    return HttpResponse("\n".join(righe), content_type="text/plain; charset=utf-8")


def manifest(request):
    from django.templatetags.static import static

    corpo = {"name": NOME, "short_name": "ACO", "lang": "it", "start_url": "/", "display": "standalone",
             "background_color": "#ffffff", "theme_color": "#0066cc", "description": DESCRIZIONE,
             "icons": [{"src": static("aco/logo.svg"), "sizes": "any", "type": "image/svg+xml"},
                       {"src": static("aco/apple-touch-icon.png"), "sizes": "180x180", "type": "image/png"}]}
    return HttpResponse(json.dumps(corpo, ensure_ascii=False), content_type="application/manifest+json")


# ---------------------------------------------------------------- immagini di anteprima (Open Graph)

BLU, BLU_SCURO, BIANCO, AMBRA = (0, 102, 204), (0, 77, 153), (255, 255, 255), (255, 193, 77)


@lru_cache(maxsize=16)
def _font(peso: str, dim: int):
    from PIL import ImageFont

    return ImageFont.truetype(str(CARATTERI / f"titillium-web-v10-latin-ext_latin-{peso}.woff2"), dim)


def _logo(d, x, y, s):
    """Il marchio di ACO (logo.svg, 64 unità) in negativo: bianco su blu."""
    u = lambda v: v * s  # noqa: E731
    d.rounded_rectangle([x, y, x + u(64), y + u(64)], radius=u(14), fill=BIANCO)
    d.rectangle([x + u(12), y + u(22), x + u(42), y + u(46)], fill=BLU)
    d.line([(x + u(12), y + u(22)), (x + u(27), y + u(34)), (x + u(42), y + u(22))], fill=BIANCO, width=round(u(3)),
           joint="curve")
    d.ellipse([x + u(36), y + u(33), x + u(54), y + u(51)], fill=BLU, outline=BIANCO, width=round(u(3)))
    d.line([(x + u(40.5), y + u(42)), (x + u(43.5), y + u(45)), (x + u(49), y + u(39))], fill=BIANCO,
           width=round(u(3)), joint="curve")


def _a_capo(testo: str, font, larghezza: int, righe_max: int) -> list[str]:
    parole, righe, riga = testo.split(), [], ""
    for p in parole:
        prova = f"{riga} {p}".strip()
        if font.getlength(prova) <= larghezza:
            riga = prova
        else:
            if riga:
                righe.append(riga)
            riga = p
        if len(righe) == righe_max:
            break
    if riga and len(righe) < righe_max:
        righe.append(riga)
    if len(righe) == righe_max and " ".join(righe) != " ".join(parole):
        while righe[-1] and font.getlength(righe[-1] + "…") > larghezza:
            righe[-1] = righe[-1][:-1]
        righe[-1] = righe[-1].rstrip(" ,.;:") + "…"
    return righe


@lru_cache(maxsize=256)
def _disegna(occhiello: str, titolo: str, sottotitolo: str, cifre: tuple, piede: str, demo_: bool) -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (1200, 630), BLU)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 560, 1200, 630], fill=BLU_SCURO)
    _logo(d, 80, 70, 1.6)
    d.text((200, 82), NOME, font=_font("700", 34), fill=BIANCO)
    d.text((200, 124), occhiello.upper(), font=_font("600", 22), fill=(204, 224, 245))
    if demo_:
        f = _font("700", 24)
        w = f.getlength("DEMO · dati inventati") + 36
        d.rounded_rectangle([1120 - w, 82, 1120, 126], radius=22, fill=AMBRA)
        d.text((1120 - w + 18, 86), "DEMO · dati inventati", font=f, fill=(92, 53, 0))
    y = 200 if cifre else 250
    for dim, righe_max in ((64, 2), (54, 3), (46, 3)):
        f = _font("700", dim)
        righe = _a_capo(titolo, f, 1040, righe_max)
        if " ".join(righe).rstrip("…") == titolo or dim == 46:
            break
    for r in righe:
        d.text((80, y), r, font=f, fill=BIANCO)
        y += int(dim * 1.12)
    limite = 410 if cifre else 545  # il sottotitolo non tocca mai le cifre né il piede
    if sottotitolo:
        for r in _a_capo(sottotitolo, _font("regular", 30), 1040, 2):
            if y + 10 + 38 > limite:
                break
            d.text((80, y + 10), r, font=_font("regular", 30), fill=(224, 236, 250))
            y += 40
    if cifre:
        x, fv, fn = 80, _font("700", 40), _font("regular", 22)
        for valore, nome in cifre[:4]:
            w = max(fv.getlength(str(valore)), fn.getlength(nome)) + 44
            d.rounded_rectangle([x, 420, x + w, 530], radius=14, fill=BLU_SCURO)
            d.text((x + 22, 432), str(valore), font=fv, fill=BIANCO)
            d.text((x + 22, 486), nome, font=fn, fill=(204, 224, 245))
            x += w + 18
    d.text((80, 577), piede, font=_font("regular", 26), fill=BIANCO)
    d.text((1120 - _font("regular", 22).getlength("FOIA via PEC · AGPL-3.0"), 580), "FOIA via PEC · AGPL-3.0",
           font=_font("regular", 22), fill=(204, 224, 245))
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _png(request, occhiello, titolo, sottotitolo="", cifre=()) -> HttpResponse:
    host = url_base(request).split("://", 1)[-1]
    png = _disegna(occhiello, titolo, sottotitolo, tuple(cifre), host, demo())
    r = HttpResponse(png, content_type="image/png")
    r["Cache-Control"] = "public, max-age=3600"
    r["ETag"] = '"' + hashlib.sha256(png).hexdigest()[:16] + '"'
    return r


def og_immagine(request, tipo="sito", codice="", did=None):
    from aco.api import letture as L
    from aco.web.templatetags.aco_ui import etichetta

    if tipo == "sito":
        return _png(request, "Piattaforma", "Richieste FOIA via PEC, tracciate e trasparenti",
                    "Singole o in campagne, con scadenze, solleciti e documenti ottenuti pubblicati.")
    if not pubbliche_attive():
        raise Http404
    try:
        if tipo == "campagne":
            return _png(request, "Trasparenza", "Campagne pubbliche",
                        "Richieste, stati, esiti e documenti ottenuti, consultabili da tutti.",
                        [(L.campagne_pubbliche().count(), "campagne")])
        if tipo == "campagna":
            c = L.campagna_pubblica(codice)
            s = L.statistiche(codice)
            positivi = sum(n for k, n in s["per_esito"].items() if k in ("accolta", "accolta_link", "parziale"))
            return _png(request, "Campagna pubblica", c.titolo, c.descrizione or "", [
                (s["pratiche"], "richieste"), (sum(s["per_esito"].values()), "con esito"), (positivi, "accolte"),
                (_documenti_campagna(c), "documenti")])
        if tipo == "pratica":
            p = L.pratica_pubblica_per_codice(codice)
            return _png(request, f"Richiesta {p.codice}", p.ente.denominazione,
                        f"Campagna «{p.campagna.titolo}»", [(etichetta(p.stato, "pratica"), "stato"), *(
                            [(etichetta(p.esito, "esito"), "esito")] if p.esito else [])])
        if tipo == "ente":
            e, pratiche = ente_pubblico(codice)
            return _png(request, f"Ente · IPA {e.codice_ipa}", e.denominazione,
                        ", ".join(x for x in (e.provincia, e.regione) if x),
                        [(pratiche.count(), "richieste pubbliche"),
                         (pratiche.exclude(esito__isnull=True).count(), "con esito")])
        if tipo == "documento":
            dd = documento_pubblico(codice, did)
            if dd is None:
                raise Http404
            return _png(request, "Documento ottenuto", dd.nome_file or "documento",
                        f"{dd.pratica.ente.denominazione} · richiesta {dd.pratica.codice}")
    except L.NonTrovato:
        raise Http404
    raise Http404


# ---------------------------------------------------------------- letture per le pagine pubbliche nuove

def _documenti_campagna(c) -> int:
    from aco.pratiche.models import DocumentoRicevuto

    return DocumentoRicevuto.objects.filter(pratica__campagna=c, pubblico=True, blob_oscurato__isnull=False).count()


def ente_pubblico(codice_ipa: str):
    """Ente con almeno una pratica in una campagna pubblica, e le sue pratiche pubbliche; altrimenti NonTrovato."""
    from aco.api import letture as L
    from aco.enti.models import Ente
    from aco.pratiche.models import Pratica

    e = Ente.objects.filter(codice_ipa=codice_ipa).first()
    pratiche = (Pratica.objects.filter(ente=e, campagna__in=L.campagne_pubbliche()).select_related("campagna")
                .order_by("-id")) if e else None
    if e is None or not pratiche.exists():
        raise L.NonTrovato(codice_ipa)
    return e, pratiche


def documento_pubblico(codice: str, did):
    """Documento pubblicato (copia oscurata) di una pratica pubblica; None se non esiste o non è pubblico."""
    from aco.api import letture as L
    from aco.pratiche.models import DocumentoRicevuto

    p = L.pratica_pubblica_per_codice(codice)
    if not str(did).isdigit():
        return None
    return (DocumentoRicevuto.objects.filter(id=int(did), pratica=p, pubblico=True,
                                             oscuramento__in=("fatto", "non_serve"), blob_oscurato__isnull=False)
            .select_related("pratica__ente", "pratica__campagna", "blob_oscurato").first())
