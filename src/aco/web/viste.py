# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pagine private (08 § 8): cruscotto, pratiche, campagne, coda di revisione, impostazioni.

Ogni azione chiama gli stessi servizi di CLI e API; le azioni che inviano o approvano chiedono conferma.
"""
from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q, Count
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from aco.api import letture as L
from aco.campagne import servizi as S
from aco.core import archivio, impostazioni
from aco.core.models import Evento
from aco.enti.models import Ente
from aco.pec import caselle as caselle_mod
from aco.pratiche import pdf as pdf_mod
from aco.pratiche import ragionevolezza, seguiti
from aco.pratiche import transizioni as tr
from aco.pratiche.models import CasellaPec, Interpretazione, MessaggioPec, Pratica, Revisione, Scadenza
from aco.pratiche.servizi import crea_pratica
from aco.campagne import categorie as cat_mod
from aco.risposte import descrivi, interpreta, registro, ripiego, scambi
from aco.web import moduli
from aco.web.guidata import persona, prossimo
from aco.web.utenti import e_amministratore, utente


def _attore(request) -> str:
    return f"utente:{utente(request).id}"


def _ambito(request):
    """Pratiche visibili: proprie e delle proprie campagne; l'amministratore le vede tutte (OPS-R07)."""
    return Pratica.objects.all() if e_amministratore(request) else L._ambito_pratiche(utente(request))


def _pratica(request, codice, *, titolare=False) -> Pratica:
    """``titolare=True``: solo proprie o delle proprie campagne, anche per l'amministratore (approvare,
    inviare e scaricare il PDF con firma e documento restano al titolare)."""
    qs = L._ambito_pratiche(utente(request)) if titolare else _ambito(request)
    p = qs.select_related("ente", "campagna", "richiedente", "casella").filter(codice=codice).first()
    if p is None:
        raise Http404
    return p


def _campagna(request, codice):
    try:
        return L.campagna_privata(utente(request), codice)
    except L.NonTrovato:
        raise Http404


def _pagina(request, qs, n=50):
    return Paginator(qs, n).get_page(request.GET.get("pagina"))


# ---------------------------------------------------------------- cruscotto (OPS-R08)

def cruscotto(request):
    if not request.user.is_authenticated:
        from aco.web.utenti import nessun_account
        if nessun_account():  # primo avvio: dritti alla procedura guidata, non al login
            return redirect("web:benvenuto")
        from django.contrib.auth.views import redirect_to_login
        return redirect_to_login(request.get_full_path())
    u = utente(request)
    passo = prossimo(u)
    pratiche = _ambito(request)  # profilo incompleto: lo dice il riquadro «Profilo da completare» del cruscotto
    oggi = date.today()
    n = impostazioni.valore("giorni_fra_richieste_per_ente", 7)
    totale = pratiche.count()
    per_esito = list(pratiche.exclude(esito=None).values("esito").annotate(n=Count("id")).order_by("-n"))
    con_esito = sum(x["n"] for x in per_esito)
    if len(per_esito) > 7:  # i più frequenti, poi «altri esiti» con il totale
        per_esito = per_esito[:6] + [{"esito": "altri", "n": sum(x["n"] for x in per_esito[6:]),
                                       "altri": [x["esito"] for x in per_esito[6:]]}]
    positivi = sum(x["n"] for x in per_esito if x["esito"] in ("accolta", "accolta_link", "parziale"))
    scadenze = (Scadenza.objects.filter(pratica__in=pratiche, stato="aperta").select_related("pratica", "pratica__ente")
                .order_by("scade_il"))
    campagne = []
    for c in L.campagne_private(u).order_by("-creata_il")[:4]:
        tot = c.pratiche.count()
        chiuse = c.pratiche.filter(stato__in=("chiusa", "annullata")).count()
        campagne.append({"c": c, "totale": tot, "chiuse": chiuse})
    return render(request, "web/cruscotto.html", {
        "passo": passo, "oggi": oggi,
        "totale": totale,
        "aperte": pratiche.exclude(stato__in=("chiusa", "annullata", "bozza")).count(),
        "in_attesa": pratiche.filter(stato__in=("consegnata", "in_attesa_risposta", "sollecitata",
                                                "sospesa_controinteressati", "riesame_inviato")).count(),
        "da_decidere": pratiche.filter(stato__in=("riesame_da_decidere", "escalation_da_decidere",
                                                  "da_classificare", "chiarimento_richiesto")).count(),
        "per_stato": pratiche.values("stato").annotate(n=Count("id")).order_by(),
        "per_esito": per_esito, "con_esito": con_esito, "positivi": positivi,
        "scadenze": scadenze[:8], "scadenze_n": scadenze.count(),
        "scadenze_vicine": scadenze.filter(scade_il__lte=oggi + timedelta(days=7)).count(),
        # order_by() vuoto: senza, l'ordinamento predefinito della revisione spezza il raggruppamento per tipo
        "revisioni": L.revisioni(u).values("tipo").annotate(n=Count("id")).order_by("-n"),
        "revisioni_n": L.revisioni(u).count(),
        "caselle": CasellaPec.objects.filter(richiedente__utente=u).order_by("ruolo", "indirizzo"),
        "campagne": campagne,
        "attivita": _attivita(pratiche),
        "giorni": n,
        "enti_recenti": pratiche.filter(data_consegna__date__gte=oggi - timedelta(days=n)).values("ente").distinct().count(),
    })


def _attivita(pratiche, n=8) -> list:
    """Ultimi eventi delle pratiche dell'utente, con la pratica collegata (l'evento ha solo l'id, 01 EVT-R03)."""
    ev = list(Evento.objects.filter(pratica_id__in=pratiche.values("id")).exclude(
        tipo__in=("scadenza.creata", "documento.descritto", "firma.apposta", "pdf.generato")).order_by("-id")[:n])
    per_id = {p.id: p for p in Pratica.objects.filter(id__in={e.pratica_id for e in ev}).select_related("ente")}
    return [{"e": e, "p": per_id.get(e.pratica_id)} for e in ev]


# ---------------------------------------------------------------- pratiche

@login_required
def pratiche(request):
    """Elenco con filtri veri (08 OPS-R31, #29): stato, esito e campagna da elenchi, ricerca per ente o codice."""
    from urllib.parse import urlencode

    from aco.pratiche.transizioni import ESITI, STATI

    base = _ambito(request)
    q = base.select_related("ente", "campagna").order_by("-id")
    f = {k: request.GET.get(k, "").strip() for k in ("stato", "esito", "campagna", "testo", "aperte")}
    if f["stato"]:
        q = q.filter(stato=f["stato"])
    if f["esito"]:
        q = q.filter(esito=f["esito"])
    if f["campagna"]:
        q = q.filter(campagna__codice=f["campagna"])
    if f["aperte"]:
        q = q.exclude(stato__in=("chiusa", "annullata", "bozza"))
    if f["testo"]:
        q = q.filter(Q(ente__denominazione__icontains=f["testo"]) | Q(codice__icontains=f["testo"])
                     | Q(ente__codice_ipa__iexact=f["testo"]))
    attivi = {k: v for k, v in f.items() if v}
    return render(request, "web/pratiche.html", {
        "pagina": _pagina(request, q, 25), "filtro": f, "attivi": attivi, "query": urlencode(attivi),
        "stati": STATI, "esiti": ESITI, "totale": base.count(),
        "campagne": L.campagne_private(utente(request)).order_by("titolo").values("codice", "titolo")})


@login_required
def pratica_nuova(request):
    u = utente(request)
    r = persona(u)
    caselle = CasellaPec.objects.filter(richiedente__utente=u)
    if r is None or not caselle.exists():
        messages.error(request, "Prima completa anagrafica e casella PEC nella procedura guidata.")
        return redirect("web:guidata", passo=prossimo(u) or "fine")
    form = moduli.Pratica(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        ente = Ente.objects.filter(codice_ipa=d["ente"].strip()).first()
        pec = d["pec"] or (ente.pec_istituzionale if ente else None)
        if ente is None:
            form.add_error("ente", "ente non trovato in IndicePA (aco enti aggiorna)")
        elif not pec:
            form.add_error("pec", "l'ente non ha PEC in IndicePA: indicala")
        else:
            tv = pdf_mod.template_versione(seguiti.TIPO_TEMPLATE[d["tipo"]])
            p = crea_pratica(ente=ente, richiedente=r, casella=caselle.first(), template_versione=tv,
                             tipo_accesso=d["tipo"], oggetto=f"Richiesta di accesso civico {d['tipo']}",
                             variabili={"documenti": [x.strip() for x in d["documenti"].splitlines() if x.strip()],
                                        "periodo": d["periodo"], "finalita": d["finalita"], "ufficio": ""},
                             pec_destinatario=pec, attore=_attore(request),
                             motivo_instradamento="manuale" if d["pec"] else "pec IndicePA")
            return redirect("web:pratica", codice=p.codice)
    return render(request, "web/pratica_nuova.html", {"form": form})


@login_required
def pratica(request, codice):
    p = _pratica(request, codice)
    titolare = _titolare(request, p)
    from aco.pratiche import manuali, segnalazioni
    return render(request, "web/pratica.html", {
        "esiti_difensore": manuali.ESITI_DIFENSORE, "motivi_anac": segnalazioni.MOTIVI,
        "p": p, "titolare": titolare, "eventi": Evento.objects.filter(pratica_id=p.id).order_by("id"),
        "scambi": scambi.conversazione(p, titolare=titolare), "soddisfa": list(scambi.SODDISFA.items()),
        "scadenze": p.scadenze.order_by("scade_il", "id"), "prossima": p.scadenze.filter(stato="aperta")
        .order_by("scade_il").first(), "oggi": date.today(),
        "revisioni": p.revisioni.exclude(stato="chiusa"), **_contesto_ripiego(p),
        # 17 CAT-R25: le tre causali di rigetto prima dell'approvazione (solo accesso generalizzato)
        "verifiche": ragionevolezza.dell_istanza(p.variabili) if titolare and p.tipo_accesso == "generalizzato"
        and p.stato in ("bozza", "approvata") else None})


def _titolare(request, p) -> bool:
    return L._ambito_pratiche(utente(request)).filter(id=p.id).exists()


def _documento(request, codice, messaggio_id, numero):
    """File di un messaggio della pratica (08 OPS-R22): quelli in uscita solo al titolare (firma e documento)."""
    p = _pratica(request, codice)
    m = p.messaggi.filter(id=messaggio_id).first()
    if m is None or (m.direzione == "uscita" and not _titolare(request, p)):
        raise Http404
    r = scambi.riga_scaricabile(m, numero)
    if r is None:
        raise Http404
    return p, m, r


@login_required
def pratica_documento(request, codice, messaggio_id, numero):
    """Scaricamento di un file o di un contenitore originale (ZIP, email allegata) di un messaggio."""
    return scambi.risposta_http(_documento(request, codice, messaggio_id, numero)[2])


@login_required
@require_POST
def pratica_metadati(request, codice, messaggio_id, numero):
    """Correzione umana della scheda di un file ricevuto (20 ANR-R08): riga nuova, la proposta resta."""
    p, m, r = _documento(request, codice, messaggio_id, numero)
    if m.direzione != "entrata":
        raise Http404
    valori = {k: (request.POST.get(k) or "").strip() or None
              for k in ("che_cosa", "titolo", "autore", "data", "protocollo", "sintesi") if k in request.POST}
    if request.POST.get("soddisfa"):
        valori["soddisfa"] = request.POST["soddisfa"]
    try:
        descrivi.correggi(r, utente(request), valori, nota=request.POST.get("nota"))
        messages.success(request, f"Scheda di «{scambi.nome_scaricamento(r)}» corretta.")
    except ValueError as e:
        messages.error(request, f"Scheda non salvata: {e}")
    return redirect(reverse("web:pratica", args=[codice]) + f"#doc-{m.id}-{r.numero}")


def _contesto_ripiego(p, dati=None) -> dict:
    """Confronto con il ripiego (17 § 6) se la pratica è in attesa di decidere dopo un diniego o un parziale."""
    v = ripiego.ultima(p)
    ctx = {"valutazione": v, "esito_dettaglio": ripiego.esito_dettaglio(p), "form_ripiego": None}
    if p.stato == "riesame_da_decidere" and p.esito_parziale in ripiego.ESITI_PARZIALI \
            and categorie_di(p) and (v is None or v.decisione != "riesame"):
        prop = ripiego.proposta(p)
        ctx.update(proposta_ripiego=prop, form_ripiego=moduli.Ripiego(dati, voci=prop["voci"]))
    return ctx


def categorie_di(p) -> list:
    try:
        return cat_mod.ripiego_di(p.variabili or {})
    except cat_mod.CategoriaNonValida:
        return []


@login_required
@require_POST
def pratica_anteprima(request, codice):
    p = _pratica(request, codice, titolare=True)
    try:
        g = seguiti.anteprima(p)
    except (seguiti.NonAmmesso, pdf_mod.ViaNonValida) as e:
        messages.error(request, str(e))
        return redirect("web:pratica", codice=codice)
    messages.info(request, f"Anteprima pronta ({g.pagine} pagine): è il file che partirà. Controllalo, poi conferma.")
    return redirect("web:pratica", codice=codice)


@login_required
def pratica_pdf(request, codice):
    """PDF della pratica (anteprima o inviato), solo al titolare: contiene firma e documento."""
    p = _pratica(request, codice, titolare=True)
    if not p.pdf_blob_id:
        raise Http404
    r = HttpResponse(archivio.leggi(p.pdf_blob_id), content_type="application/pdf")
    r["Content-Disposition"] = f'inline; filename="{p.codice}.pdf"'
    r["Cache-Control"] = "no-store"
    return r


@login_required
@require_POST
def pratica_invia(request, codice):
    """Approvazione sullo sha256 mostrato (T01) e accodamento (T02), solo con la casella di conferma spuntata."""
    p = _pratica(request, codice, titolare=True)
    if request.POST.get("conferma") != "si":
        messages.error(request, "Spunta la conferma per inviare.")
        return redirect("web:pratica", codice=codice)
    try:
        if p.stato == "bozza":  # se accoda fallisce la pratica resta «approvata» e si riprova
            seguiti.approva(p, request.POST.get("sha256", ""), attore=_attore(request))
        seguiti.accoda(p)
    except (seguiti.NonAmmesso, pdf_mod.ViaNonValida, tr.TransizioneNonAmmessa) as e:
        messages.error(request, str(e))
        return redirect("web:pratica", codice=codice)
    messages.success(request, "Richiesta in coda: parte con il prossimo giro di invio, nella finestra 9-12.")
    return redirect("web:pratica", codice=codice)


AZIONI_PRATICA = ("correggi-destinatario", "riformula", "difensore", "esito-difensore", "segnala-anac")


def _azione_pratica(request, p, azione) -> str:
    """T08, T16, T25, T26, T27 dalla pagina della pratica: stessi servizi di CLI e demo (03 § 5)."""
    from aco.pratiche import manuali, segnalazioni

    attore, post = _attore(request), request.POST
    data = moduli.DataFacoltativa(post)
    il = data.cleaned_data["data"] if data.is_valid() else None
    if azione == "correggi-destinatario":
        manuali.correggi_destinatario(p, post.get("pec", ""), attore=attore, fonte=post.get("fonte") or None)
        return "Destinatario corretto: la richiesta è di nuovo in coda (T08)."
    if azione == "riformula":
        if post.get("conferma") != "si":
            raise manuali.NonAmmesso("spunta la conferma: la riformulazione parte verso l'ente")
        manuali.riformula(p, post.get("testo", ""), attore=attore)
        return "Riformulazione in coda: alla consegna ripartono i 30 giorni (T16)."
    if azione == "difensore":
        manuali.difensore_civico(p, attore=attore, difensore=post.get("difensore") or None, il=il,
                                 notificato=post.get("notificato") == "si")
        return "Ricorso al difensore civico registrato: 30 giorni per la pronuncia (T25)."
    if azione == "esito-difensore":
        manuali.esito_difensore(p, post.get("esito", ""), attore=attore, il=il, nota=post.get("nota") or None)
        return "Esito del difensore civico registrato (T26)."
    try:
        codice = segnalazioni.prepara([p], post.get("motivo", ""), attore=attore, nota=post.get("nota") or None)
    except segnalazioni.NonAmmessa as e:
        raise manuali.NonAmmesso(str(e)) from e
    return f"Segnalazione {codice} preparata (T27): non parte da sola, la trovi fra le revisioni."


@login_required
@require_POST
def pratica_azione(request, codice, azione):
    """Azioni manuali dalla pagina della pratica: T08, T14, T16, T22, T25, T26, T27 e confronto con il ripiego."""
    from aco.pratiche import manuali

    p = _pratica(request, codice, titolare=True)
    if azione in AZIONI_PRATICA:
        try:
            messages.success(request, _azione_pratica(request, p, azione))
        except tr.TransizioneNonAmmessa as e:
            messages.error(request, str(e))
        return redirect("web:pratica", codice=codice)
    form = moduli.DataFacoltativa(request.POST)
    if azione == "ripiego":
        ctx = _contesto_ripiego(p, request.POST)
        f = ctx["form_ripiego"]
        if f is None or not f.is_valid():
            messages.error(request, "Confronto con il ripiego non disponibile o modulo non valido.")
            return redirect("web:pratica", codice=codice)
        try:
            v = ripiego.valuta(p, utente(request), f.cleaned_data["ricevute"],
                               decisione=f.cleaned_data["decisione"] or None, nota=f.cleaned_data["nota"] or None,
                               attore=_attore(request))
        except ripiego.NonValutabile as e:
            messages.error(request, str(e))
            return redirect("web:pratica", codice=codice)
        messages.success(request, "Ripiego soddisfatto: pratica chiusa come «parziale, utile»."
                         if v.decisione == "parziale_utile" else
                         "Ripiego non soddisfatto: gli argomenti sono pronti per il riesame (decidi tu se inviarlo).")
        return redirect("web:pratica", codice=codice)
    if azione not in ("riprendi-termine", "garante") or not form.is_valid():
        messages.error(request, "Azione o data non valida.")
        return redirect("web:pratica", codice=codice)
    try:
        if azione == "riprendi-termine":
            manuali.riprendi_termine(p, form.cleaned_data["data"], attore=_attore(request))
            messages.success(request, "Sospensione chiusa: termine ricalcolato.")
        else:
            manuali.garante_sentito(p, form.cleaned_data["data"], attore=_attore(request))
            messages.success(request, "Registrato il parere del Garante: termine del riesame prorogato.")
    except tr.TransizioneNonAmmessa as e:
        messages.error(request, str(e))
    return redirect("web:pratica", codice=codice)


@login_required
@require_POST
def pratica_zip(request, codice):
    """ZIP della pratica come prova (10 DLP-R01): solo al titolare, mai in cache (DLP-R02).

    POST con CSRF: l'esportazione scrive l'evento ``pratica.esportata``, un prefetch non deve farlo.
    """
    from aco.pratiche import esporta

    p = _pratica(request, codice, titolare=True)
    r = HttpResponse(esporta.zip_pratica(p, attore=_attore(request)), content_type="application/zip")
    r["Content-Disposition"] = f'attachment; filename="{p.codice}.zip"'
    r["Cache-Control"] = "no-store"
    return r


@login_required
def esporta(request):
    """Esportazione in blocco delle proprie pratiche (10 § 10, DLP-R01; art. 20 GDPR): GET mostra quante sono,
    POST con CSRF scarica lo ZIP. Lo ZIP si compone in un file temporaneo anonimo nella cartella dati (0600,
    cancellato alla chiusura) e si scarica a pezzi. Generazione a richiesta, non in un task con link di 7 giorni:
    scostamento da DLP-R02 [decisione di Fabio pendente]."""
    import tempfile

    from django.conf import settings
    from django.http import FileResponse

    from aco.pratiche import esporta as E

    q = L._ambito_pratiche(utente(request)).order_by("id")
    if request.method != "POST":
        return render(request, "web/esporta.html", {"n": q.count()})
    cartella = settings.DATI / "esportazioni"
    cartella.mkdir(mode=0o700, parents=True, exist_ok=True)
    f = tempfile.TemporaryFile(dir=cartella)  # 0600, senza nome: sparisce alla chiusura
    E.zip_in_blocco(q.iterator(), f, attore=_attore(request))
    f.seek(0)
    r = FileResponse(f, as_attachment=True, filename="accesso-civico-pratiche.zip", content_type="application/zip")
    r["Cache-Control"] = "no-store"
    return r


# ---------------------------------------------------------------- campagne (04)

@login_required
def campagne(request):
    """Schede delle campagne con avanzamento, esiti e barra per stato (08 OPS-R32, #29)."""
    voci = []
    for c in L.campagne_private(utente(request)).order_by("-creata_il"):
        per_stato = list(c.pratiche.values("stato").annotate(n=Count("id")).order_by())
        tot = sum(x["n"] for x in per_stato)
        chiuse = sum(x["n"] for x in per_stato if x["stato"] in ("chiusa", "annullata"))
        esiti = dict(c.pratiche.exclude(esito=None).values_list("esito").annotate(n=Count("id")).order_by())
        voci.append({"c": c, "totale": tot, "chiuse": chiuse, "per_stato": per_stato,
                     "positivi": sum(esiti.get(k, 0) for k in ("accolta", "accolta_link", "parziale")),
                     "con_esito": sum(esiti.values()), "righe": c.righe.count()})
    return render(request, "web/campagne.html", {"campagne": voci})


@login_required
def campagna_nuova(request):
    u = utente(request)
    r = persona(u)
    caselle = CasellaPec.objects.filter(richiedente__utente=u)
    form = moduli.Campagna(request.POST or None, caselle=caselle)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        limiti = {k: d[k] for k in ("giorni_fra_richieste_per_ente", "invii_giorno_campagna") if d.get(k)}
        if d.get("finestra_inizio") is not None or d.get("finestra_fine") is not None:  # LIM-07 (D-27)
            limiti["finestra_oraria"] = [d.get("finestra_inizio") or 0, d.get("finestra_fine") or 24]
        try:
            c = S.crea(utente=u, codice=d["codice"], titolo=d["titolo"], descrizione=d["descrizione"] or None,
                       richiedente=d["casella"].richiedente, casella=d["casella"], pubblica=d["pubblica"],
                       tipo=d["tipo"], limiti=limiti, categoria=d.get("categoria_richiesta") or None,
                       caselle_invio=list(d.get("caselle_invio") or []),
                       casella_ricezione=d.get("casella_ricezione"))
            return redirect("web:campagna", codice=c.codice)
        except S.CampagnaNonAmmessa as e:
            form.add_error(None, str(e))
        except IntegrityError:  # codice già usato
            form.add_error("codice", "codice già usato")
    return render(request, "web/campagna_nuova.html", {"form": form, "persona": r})


@login_required
def campagna(request, codice):
    c = _campagna(request, codice)
    prova = S.ultima_prova(c)
    from datetime import datetime, timezone

    from aco.pec import pool
    return render(request, "web/campagna.html", {
        "c": c, "pool": pool.riepilogo(c, datetime.now(timezone.utc), (c.limiti or {}).get("finestra_oraria")),
        "ricezione": pool.casella_ricezione_istanza(c.richiedente_id) if not c.casella_ricezione_id else c.casella_ricezione, "righe": _pagina(request, c.righe.select_related("ente", "pratica").order_by("numero_riga")),
        "form_righe": moduli.Righe(), "prova": prova.dati if prova else None,
        "per_stato": c.pratiche.values("stato").annotate(n=Count("id")).order_by("stato"),
        "per_esito": c.pratiche.exclude(esito=None).values("esito").annotate(n=Count("id")).order_by("-n"),
        "totale": c.pratiche.count(), "chiuse": c.pratiche.filter(stato__in=("chiusa", "annullata")).count(),
        "con_esito": c.pratiche.exclude(esito=None).count(),
        "positivi": c.pratiche.filter(esito__in=("accolta", "accolta_link", "parziale")).count(),
        "righe_ok": c.righe.filter(esito_validazione="ok").count(), "righe_n": c.righe.count(),
        "link_pratiche": f"/io/pratiche/?campagna={c.codice}&",
        "silenzi": c.pratiche.filter(stato="riesame_da_decidere", esito_parziale="silenzio",
                                     tipo_accesso="generalizzato").select_related("ente"),
        "analisi": _analisi(c),
    })


def _analisi(c) -> dict:
    """Sezione «Analisi delle risposte» (20): schema di estrazione, KPI, numero di estrazioni."""
    from aco.pratiche.models import Estrazione
    from aco.risposte import kpi

    d = kpi.kpi_campagna(c)
    return {**d, "estrazioni": Estrazione.objects.filter(messaggio__pratica__campagna=c).count()}


@login_required
def campagna_analisi(request, codice, cosa, formato):
    """Esportazioni della web per chi non usa l'API: KPI o estrazioni, JSON o CSV (20 ANR-R33, R40)."""
    import json as _json

    from aco.risposte import estrai, kpi

    c = _campagna(request, codice)
    if cosa not in ("kpi", "estrazioni") or formato not in ("json", "csv"):
        raise Http404
    if cosa == "kpi":
        d = kpi.kpi_campagna(c)
        corpo = kpi.csv_kpi(d) if formato == "csv" else _json.dumps(d, ensure_ascii=False, indent=1, default=str)
    else:
        righe = estrai.esporta_campagna(c)
        corpo = estrai.csv_export(righe) if formato == "csv" else _json.dumps(righe, ensure_ascii=False, indent=1,
                                                                               default=str)
    r = HttpResponse(corpo, content_type=("text/csv" if formato == "csv" else "application/json") + "; charset=utf-8")
    r["Content-Disposition"] = f'attachment; filename="{c.codice}-{cosa}.{formato}"'
    return r


@login_required
@require_POST
def campagna_azione(request, codice, azione):
    c = _campagna(request, codice)
    u, attore = utente(request), _attore(request)
    try:
        if azione == "righe":
            form = moduli.Righe(request.POST, request.FILES)
            if not form.is_valid():
                raise S.CampagnaNonAmmessa("modulo non valido: " + "; ".join(
                    f"{k}: {' '.join(v)}" for k, v in form.errors.items()))
            testo = form.cleaned_data.get("csv") or ""
            if form.cleaned_data.get("file"):
                grezzo = form.cleaned_data["file"].read()
                try:
                    testo = grezzo.decode("utf-8-sig")
                except UnicodeDecodeError:
                    raise S.CampagnaNonAmmessa("il file non è in UTF-8: da Excel salvalo come "
                                               "«CSV UTF-8 (delimitato da virgole)» e ricaricalo")
            if not testo.strip():
                raise S.CampagnaNonAmmessa("nessuna riga: carica un file CSV o incolla il testo")
            comuni = {"documenti": [form.cleaned_data["documento_comune"]]} if form.cleaned_data.get("documento_comune") else None
            rap = S.carica_righe(c, S.righe_da_csv(testo), variabili_comuni=comuni, attore=attore)
            messages.success(request, f"Righe accettate: {rap['righe_accettate']}, scartate: {len(rap['scartate'])}.")
            for s in rap["scartate"][:20]:
                messages.warning(request, f"Riga {s['riga']} ({s['codice_ipa']}): {s['motivo']}")
        elif azione == "prova":
            rap = S.prova_a_secco(c, attore=attore)
            (messages.success if rap.get("esito") == "ok" else messages.error)(
                request, f"Prova a secco: {rap.get('esito')}. Nessun invio, nessuno slot prenotato.")
        elif azione == "approva":
            if request.POST.get("conferma") != "si":
                raise S.CampagnaNonAmmessa("spunta la conferma per approvare")
            S.approva(c, u, mezzo="web")
            messages.success(request, "Campagna approvata.")
        elif azione == "avvia":
            S.avvia(c, attore=attore, nota=request.POST.get("nota") or None)
            messages.success(request, "Campagna in invio: lo scheduler mette in coda rispettando i limiti.")
        elif azione == "sospendi":
            S.sospendi(c, request.POST.get("motivo") or "sospesa a mano", attore=attore)
            messages.success(request, "Campagna sospesa: nessun nuovo invio; i seguiti continuano.")
        elif azione == "riesame":
            if request.POST.get("conferma") != "si":
                raise S.CampagnaNonAmmessa("spunta la conferma per il riesame in blocco")
            ids = request.POST.getlist("pratica")
            q = seguiti.silenzi_da_riesaminare(c.pratiche.all())
            if ids:
                q = q.filter(codice__in=ids)
            esito = seguiti.riesame_in_blocco(list(q), attore=attore)
            messages.success(request, f"Riesame in blocco: {len(esito['accodati'])} in coda, "
                                      f"{len(esito['esclusi'])} esclusi.")
        else:
            raise Http404
    except (S.CampagnaNonAmmessa, PermissionError, seguiti.NonAmmesso) as e:
        messages.error(request, str(e))
    return redirect("web:campagna", codice=codice)


# ---------------------------------------------------------------- categorie di richiesta (17)

@login_required
def categorie_vista(request):
    form = moduli.CategoriaImporta(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        testo = form.cleaned_data.get("testo") or ""
        if form.cleaned_data.get("file"):
            testo = form.cleaned_data["file"].read()
        try:
            if not testo.strip():
                raise cat_mod.CategoriaNonValida("incolla il testo o scegli un file")
            esito = cat_mod.importa(testo, utente=utente(request), attore=_attore(request))
            for e in esito:
                messages.success(request, f"{e['codice']}: versione {e['versione']}"
                                          + ("" if e["nuova_versione"] else " (invariata)"))
            return redirect("web:categorie")
        except (cat_mod.CategoriaNonValida, PermissionError) as e:
            form.add_error(None, str(e))
    return render(request, "web/categorie.html", {"categorie": cat_mod.elenco(), "form": form})


@login_required
def categoria(request, codice):
    n = request.GET.get("versione")
    try:
        cv = cat_mod.trova(f"{codice}@{n}" if n and n.isdigit() else codice)
    except cat_mod.CategoriaNonValida:
        raise Http404
    return render(request, "web/categoria.html", {
        "cv": cv, "d": cv.dati, "ripiego": cat_mod.ripiego_per_testo(cv.dati.get("ripiego", [])),
        "verifiche": ragionevolezza.dell_istanza({"documenti": cv.dati.get("documenti_richiesti") or [],
                                                  "periodo": cv.dati.get("periodo"), "riferimento": "categoria"}),  # CIG e periodo nelle righe
        "versioni": cv.categoria.versioni.order_by("-versione"),
        "campagne": L.campagne_private(utente(request)).filter(categoria_versione__categoria=cv.categoria)})


@login_required
def categoria_esporta(request, codice, formato):
    n = request.GET.get("versione")
    try:
        cv = cat_mod.trova(f"{codice}@{n}" if n and n.isdigit() else codice)
        testo = cat_mod.esporta(cv, {"yaml": "yaml", "json": "json"}[formato])
    except (cat_mod.CategoriaNonValida, KeyError):
        raise Http404
    r = HttpResponse(testo, content_type="application/yaml; charset=utf-8" if formato == "yaml"
                     else "application/json")
    r["Content-Disposition"] = f'attachment; filename="{codice}-v{cv.versione}.{formato}"'
    return r


# ---------------------------------------------------------------- coda di revisione (05, 08 § 8.1)

@login_required
def revisioni(request):
    from aco.pratiche.models import Estrazione
    from aco.risposte import estrai, pubblica

    u = utente(request)
    msg = registro.da_classificare(u).select_related("pratica", "pratica__ente").order_by("id")
    proposte = Estrazione.objects.filter(messaggio__pratica__in=L._ambito_pratiche(u))
    return render(request, "web/revisioni.html", {
        "pagina": _pagina(request, msg, 20), "altre": L.revisioni(u).exclude(tipo="interpretazione"),
        "da_pubblicare": pubblica.da_rivedere(u).count(),
        "estrazioni": sum(1 for x in estrai.correnti(proposte) if x.stato == "proposta")})


@login_required
def revisione_altra(request, rid):
    """Revisioni che non sono interpretazioni (01 § 5.10): smistamento della posta, ricevute orfane, anomalie PEC,
    scadenze, segnalazioni ANAC preparate. Ogni decisione chiama il servizio e chiude la revisione."""
    from aco.pec import smistamento
    from aco.pratiche import revisioni as R

    u = utente(request)
    r = L.revisioni(u).filter(id=rid).exclude(tipo="interpretazione").select_related("messaggio", "ricevuta").first()
    if r is None:
        raise Http404
    if request.method == "POST":
        azione, nota, attore = request.POST.get("azione"), request.POST.get("nota") or None, _attore(request)
        try:
            if r.tipo == "messaggio_non_collegato" and azione == "collega":
                p = smistamento.collega(r.messaggio, attore=attore, codice=request.POST.get("codice") or None,
                                        nota=nota)
                messages.success(request, f"Messaggio collegato a {p.codice}: ora è {p.stato}.")
            elif r.tipo == "messaggio_non_collegato" and azione == "estraneo":
                smistamento.estraneo(r.messaggio, attore=attore, nota=nota)
                messages.success(request, "Messaggio segnato come estraneo alle pratiche.")
            elif r.tipo == "ricevuta_orfana" and azione in ("estranea", "collega"):
                smistamento.ricevuta(r, azione, attore=attore, message_id=request.POST.get("message_id"), nota=nota)
                messages.success(request, "Ricevuta orfana decisa.")
            elif azione == "chiudi":
                R.chiudi(r, request.POST.get("decisione") or "presa_visione", attore=attore, nota=nota)
                messages.success(request, "Revisione chiusa.")
            else:
                raise Http404
            return redirect("web:revisioni")
        except (smistamento.NonCollegabile, R.NonDecidibile, tr.TransizioneNonAmmessa) as e:
            messages.error(request, str(e))
    testo = ""
    if r.messaggio_id:
        from aco.risposte.testo import del_messaggio

        try:
            testo = del_messaggio(r.messaggio)[:4000]
        except Exception:  # noqa: BLE001 — busta illeggibile: si decide dai metadati
            testo = ""
    decisioni = {"pec_anomalia": ["presa_visione", "consegna_valida", "consegna_non_valida", "da_reinviare_a_mano"],
                 "scadenza": ["presa_visione", "decisione_presa"],
                 "segnalazione_anac": ["inviata_a_mano", "scartata", "da_rivedere_piu_avanti"],
                 "campagna_sospesa": ["presa_visione"]}.get(r.tipo, ["presa_visione"])
    return render(request, "web/revisione_altra.html", {"r": r, "testo": testo, "decisioni": decisioni})


# ---------------------------------------------------------------- pubblicazione con oscuramento (15 § 6)

@login_required
def pubblicazione(request):
    from aco.risposte import pubblica

    return render(request, "web/pubblicazione.html",
                  {"pagina": _pagina(request, pubblica.da_rivedere(utente(request)), 20)})


@login_required
def pubblicazione_documento(request, did):
    """Originale e copia oscurata affiancati; pubblica, ripeti con parole aggiunte o segna come non pubblicabile.
    Niente si pubblica senza questa decisione (ANO-R01)."""
    from aco.risposte import pubblica

    u = utente(request)
    d = pubblica.da_rivedere(u).filter(id=did).first()
    if d is None:
        raise Http404
    if request.method == "POST":
        azione = request.POST.get("azione")
        try:
            if azione == "pubblica":
                if request.POST.get("conferma") != "si":
                    raise pubblica.NonPubblicabile("spunta la conferma: hai controllato la copia oscurata")
                pubblica.approva(d, u)
                messages.success(request, f"{d.nome_file} pubblicato nella pagina pubblica della pratica.")
                return redirect("web:pubblicazione")
            if azione == "ripeti":
                parole = [x.strip() for x in (request.POST.get("parole") or "").splitlines() if x.strip()]
                if not parole:
                    raise pubblica.NonPubblicabile("scrivi almeno una parola da oscurare, una per riga")
                pubblica.ripeti(d, u, parole)
                messages.info(request, "Oscuramento ripetuto con le parole aggiunte: ricontrolla la copia.")
                return redirect("web:pubblicazione_documento", did=d.id)
            if azione == "scarta":
                pubblica.scarta(d, u, nota=request.POST.get("nota") or None)
                messages.success(request, "Il documento resta privato (non pubblicabile).")
                return redirect("web:pubblicazione")
            raise Http404
        except pubblica.NonPubblicabile as e:
            messages.error(request, str(e))
    return render(request, "web/pubblicazione_documento.html", {
        "d": d, "originale": pubblica.testo(d, oscurato=False)[:20000],
        "oscurato": pubblica.testo(d, oscurato=True)[:20000]})


@login_required
def pubblicazione_file(request, did):
    """La copia oscurata come scaricamento, per controllarla prima di pubblicarla."""
    from aco.risposte import pubblica

    d = pubblica.da_rivedere(utente(request)).filter(id=did, blob_oscurato__isnull=False).first()
    if d is None:
        raise Http404
    return _file_oscurato(d)


def _file_oscurato(d):
    from django.utils.http import content_disposition_header

    r = HttpResponse(archivio.leggi(d.blob_oscurato_id),
                     content_type="application/pdf" if d.nome_file.endswith(".pdf") else "text/plain; charset=utf-8")
    r["Content-Disposition"] = content_disposition_header(True, d.nome_file)
    r["X-Content-Type-Options"] = "nosniff"
    r["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return r


# ---------------------------------------------------------------- estrazioni, campo per campo (20 ANR-R25)

def _estrazioni_da_decidere(u):
    from aco.pratiche.models import Estrazione
    from aco.risposte import estrai

    q = Estrazione.objects.filter(messaggio__pratica__in=L._ambito_pratiche(u))
    return sorted((x for x in estrai.correnti(q) if x.stato == "proposta"), key=lambda x: x.id)


@login_required
def estrazioni(request):
    return render(request, "web/estrazioni.html", {"pagina": _pagina(request, _estrazioni_da_decidere(utente(request)), 30)})


@login_required
def estrazione(request, eid):
    """Ogni campo con valore, citazione e confidenza: si conferma, si corregge il valore o si toglie il campo.
    Senza modifiche è una conferma; con modifiche una correzione (riga nuova, la proposta resta, ANR-R25)."""
    from aco.risposte import estrai

    u = utente(request)
    x = next((e for e in _estrazioni_da_decidere(u) if e.id == eid), None)
    if x is None:
        raise Http404
    valori = x.dati.get("valori") or []
    if request.method == "POST":
        azione, nota = request.POST.get("azione"), request.POST.get("nota") or None
        try:
            if azione == "scarta":
                estrai.decidi(x, u, "scarta", nota=nota)
                messages.success(request, "Estrazione scartata.")
                return redirect("web:estrazioni")
            nuovi, cambiato = [], False
            for i, v in enumerate(valori):
                if request.POST.get(f"togli_{i}") == "si":
                    cambiato = True
                    continue
                grezzo = request.POST.get(f"valore_{i}", "")
                prima = "" if v.get("valore") is None else str(v.get("valore"))
                if grezzo.strip() != prima.strip() or not v.get("valido"):
                    cambiato = True
                nuovi.append({"campo": v["campo"], "valore": grezzo.strip() if grezzo.strip() != prima.strip()
                              else v.get("valore"), "riga": v.get("riga") or 0, "cig": v.get("cig"),
                              "citazione": v.get("citazione") or ""})
            if not cambiato:
                estrai.decidi(x, u, "conferma", nota=nota)
                messages.success(request, "Estrazione confermata.")
            else:
                if not nuovi:
                    raise ValueError("hai tolto tutti i campi: usa «Scarta»")
                estrai.decidi(x, u, "correggi", valori=nuovi, nota=nota)
                messages.success(request, "Estrazione corretta.")
            return redirect("web:estrazioni")
        except ValueError as e:
            messages.error(request, f"Non salvata: {e}")
    return render(request, "web/estrazione.html", {"x": x, "valori": list(enumerate(valori))})


@login_required
def revisione(request, messaggio_id):
    u = utente(request)
    m = registro._visibili(u).select_related("pratica", "pratica__ente").filter(id=messaggio_id).first()
    if m is None:
        raise Http404
    proposta = m.interpretazioni.order_by("-id").first()
    form = moduli.Classifica(request.POST or None, initial={"tipo": proposta.tipo if proposta else "altro"})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        corregge = not proposta or d["tipo"] != proposta.tipo
        if corregge and not d["sintesi"]:
            form.add_error("sintesi", "scrivi il motivo della correzione (OPS-R03)")
        else:
            try:
                dati = {"tipo": d["tipo"], **({"sintesi": d["sintesi"]} if d["sintesi"] else {})} if corregge else {}
                if d["motivi_diniego"]:
                    dati["motivi_diniego"] = d["motivi_diniego"]
                dettagli = {k: d[k].isoformat() for k in ("sospensione_inizio", "sospensione_fine") if d[k]}
                interpreta.conferma(m, u, dati=dati or None, dettagli=dettagli)
                messages.success(request, "Classificazione registrata.")
                m.pratica.refresh_from_db()
                if _contesto_ripiego(m.pratica)["form_ripiego"] is not None:  # 17 CAT-R31: subito il confronto
                    messages.info(request, "Diniego o accoglimento parziale: confronta la risposta con il ripiego.")
                    return redirect("web:pratica", codice=m.pratica.codice)
                return redirect("web:revisioni")
            except ValueError as e:
                form.add_error(None, str(e))
    testo, sha = registro.input_di(m)
    voci = [{**v, "etichetta": cat_mod.MOTIVI_RIPIEGO[v["motivo"]][0]} for v in categorie_di(m.pratica)]
    return render(request, "web/revisione.html", {"m": m, "proposta": proposta, "form": form, "testo": testo,
                                                  "sha": sha, "ripiego": voci})


# ---------------------------------------------------------------- impostazioni

@login_required
def impostazioni_vista(request):
    u = utente(request)
    amm = e_amministratore(request)
    form = moduli.Impostazioni(request.POST or None, initial={
        "giorni_fra_richieste_per_ente": impostazioni.valore("giorni_fra_richieste_per_ente", 7),
        "cancella_posta_estranea": impostazioni.interruttore("cancella_posta_estranea")})
    if request.method == "POST" and "prova" in request.POST:
        c = CasellaPec.objects.filter(richiedente__utente=u, id=request.POST.get("prova")).first()
        if c is None:
            raise Http404
        e = caselle_mod.prova(c)
        (messages.success if e["ok"] else messages.error)(request, f"{c.indirizzo}: SMTP {e['smtp']}, IMAP {e['imap']}")
        return redirect("web:impostazioni")
    if request.method == "POST":
        if not amm:
            raise Http404  # parametri d'istanza: solo l'amministratore
        if form.is_valid():
            nomi = ["giorni_fra_richieste_per_ente"]
            if not impostazioni.da_configurazione("cancella_posta_estranea"):
                nomi.append("cancella_posta_estranea")  # accesa da config: si mostra, non si salva nel db
            with transaction.atomic():
                for nome in nomi:
                    impostazioni.imposta(nome, form.cleaned_data[nome], attore=_attore(request))
            messages.success(request, "Impostazioni salvate.")
            return redirect("web:impostazioni")
    return render(request, "web/impostazioni.html", {
        "form": form, "amministratore": amm, "caselle": CasellaPec.objects.filter(richiedente__utente=u),
        "posta_da_config": impostazioni.da_configurazione("cancella_posta_estranea"),
        "conf": settings.CONF})
