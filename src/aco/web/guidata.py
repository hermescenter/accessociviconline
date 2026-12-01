# SPDX-License-Identifier: AGPL-3.0-or-later
"""Procedura guidata del primo avvio (12 § 3, M5): account, anagrafica, persona giuridica, casella PEC con
prova, documento d'identità, firma (foto o generata, anteprima animata), limite per ente.

Ogni passo salva subito nel database: si può interrompere e riprendere. Il passo corrente si ricava dai dati.
"""
import os
from datetime import date, datetime, timezone
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render

from aco import firme
from aco.core import archivio, impostazioni
from aco.pec import caselle
from aco.pratiche.models import CasellaPec, DocumentoRichiedente, Rappresentanza, Richiedente
from aco.web import moduli
from aco.web.utenti import crea_account, e_amministratore, nessun_account, utente

PASSI = [("anagrafica", "Anagrafica"), ("organizzazione", "Organizzazione"), ("casella", "Casella PEC"),
         ("documenti", "Documento d'identità"), ("firma", "Firma"), ("limiti", "Limite per ente")]


def persona(u) -> Richiedente | None:
    return u.richiedenti.filter(tipo="persona_fisica").order_by("id").first()


def stato(u) -> dict:
    """Passi completati, ricavati dai dati (la procedura riprende dove si era fermata)."""
    r = persona(u)
    return {"anagrafica": r is not None,
            "organizzazione": r is not None and (r.rappresenta.exists() or (r.dati_personali or {}).get("solo_persona")),
            "casella": CasellaPec.objects.filter(richiedente__utente=u).exists(),
            "documenti": r is not None and r.documenti.exists(),
            "firma": r is not None and firme.attiva(r) is not None,
            # per utente, non per istanza: ognuno vede la spiegazione del limite per ente
            "limiti": r is not None and bool((r.dati_personali or {}).get("guidata_completata"))}


def prossimo(u) -> str | None:
    s = stato(u)
    return next((k for k, _ in PASSI if not s[k]), None)


def _pagina(request, passo, form=None, **ctx):
    u = utente(request)
    fatti = stato(u)
    return render(request, f"web/guidata/{passo}.html", {"passi": [(k, n, fatti[k]) for k, n in PASSI],
                                                         "passo": passo, "form": form, **ctx})


def inizio(request):
    """Primo avvio: senza account si crea il primo (amministratore) e si entra subito.

    Solo in modalità locale e solo da 127.0.0.1/::1: in modalità server il primo account si crea da terminale
    (``aco createsuperuser``), così un'istanza appena avviata non finisce a chi apre per primo la pagina.
    """
    if not nessun_account():
        if request.user.is_authenticated:
            return redirect("web:guidata", passo=prossimo(utente(request)) or "fine")
        return redirect("web:accesso")
    if settings.CONF.modalita == "server" or request.META.get("REMOTE_ADDR") not in ("127.0.0.1", "::1"):
        return render(request, "web/guidata/da_terminale.html", status=403)
    form = moduli.Account(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        with transaction.atomic():  # IMMEDIATE: controllo e creazione insieme, niente due amministratori
            if not nessun_account():
                return redirect("web:accesso")
            crea_account(d["email"], d["password"], d["nome"], amministratore=True)
        from django.contrib.auth import authenticate
        login(request, authenticate(request, username=d["email"].lower(), password=d["password"]))
        return redirect("web:guidata", passo="anagrafica")
    return render(request, "web/guidata/account.html", {"form": form, "passo": "account",
                                                           "passi": [(k, n, False) for k, n in PASSI]})


@login_required
def passo(request, passo):
    viste = {"anagrafica": _anagrafica, "organizzazione": _organizzazione, "casella": _casella,
             "documenti": _documenti, "firma": _firma, "limiti": _limiti}
    if passo == "fine":
        return _pagina(request, "fine")
    if passo not in viste:
        raise Http404
    u = utente(request)
    if passo != "anagrafica" and persona(u) is None:
        return redirect("web:guidata", passo="anagrafica")
    return viste[passo](request, u)


def _avanti(request, u):
    return redirect("web:guidata", passo=prossimo(u) or "fine")


def _anagrafica(request, u):
    r = persona(u)
    iniziali = {"denominazione": r.denominazione, "codice_fiscale": r.codice_fiscale,
                "nome_pubblico": r.nome_pubblico, **(r.dati_personali or {})} if r else {}
    form = moduli.Anagrafica(request.POST or None, initial=iniziali)
    if request.method == "POST" and form.is_valid():
        d = dict(form.cleaned_data)
        base = {"denominazione": d.pop("denominazione"), "codice_fiscale": d.pop("codice_fiscale"),
                "nome_pubblico": d.pop("nome_pubblico") or None}
        if d.get("data_nascita"):
            d["data_nascita"] = d["data_nascita"].isoformat()
        dati = {**((r.dati_personali or {}) if r else {}), **{k: v for k, v in d.items() if v}}
        if r:
            Richiedente.objects.filter(id=r.id).update(dati_personali=dati, **base)
        else:
            Richiedente.objects.create(utente=u, tipo="persona_fisica", dati_personali=dati,
                                       creato_il=datetime.now(timezone.utc), **base)
        messages.success(request, "Anagrafica salvata.")
        return _avanti(request, u)
    return _pagina(request, "anagrafica", form)


def _organizzazione(request, u):
    r = persona(u)
    form = moduli.PersonaGiuridica(request.POST or None, request.FILES or None)
    if request.method == "POST" and "salta" in request.POST:
        Richiedente.objects.filter(id=r.id).update(dati_personali={**(r.dati_personali or {}), "solo_persona": True})
        return _avanti(request, u)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        with transaction.atomic():
            pg, _ = Richiedente.objects.get_or_create(
                codice_fiscale=d["codice_fiscale"],
                defaults={"utente": u, "tipo": "persona_giuridica", "denominazione": d["denominazione"],
                          "dati_personali": {"sede": d["sede"]}, "creato_il": datetime.now(timezone.utc)})
            if pg.utente_id != u.id:  # messaggio neutro: non dice chi è registrato sull'istanza
                form.add_error("codice_fiscale", "non puoi collegare questa organizzazione da qui: "
                                                 "chiedi all'amministratore dell'istanza")
                return _pagina(request, "organizzazione", form, persona=r)
            blob = None
            if d.get("delega"):
                blob = archivio.salva(d["delega"].read(), tipo_mime=d["delega"].content_type or "application/pdf",
                                      nome_origine="delega", privato=True, contiene_dati_personali=True)
            rap = Rappresentanza.objects.filter(persona_fisica=r, persona_giuridica=pg).first()
            if rap:  # procedura rivista con la stessa organizzazione: si aggiorna, niente doppioni
                rap.rapporto, rap.documento_blob = d["rapporto"], blob or rap.documento_blob
                rap.save(update_fields=["rapporto", "documento_blob"])
            else:
                Rappresentanza.objects.create(persona_fisica=r, persona_giuridica=pg, rapporto=d["rapporto"],
                                              documento_blob=blob, valido_dal=date.today())
        messages.success(request, f"Collegata l'organizzazione {pg.denominazione}.")
        return _avanti(request, u)
    return _pagina(request, "organizzazione", form, persona=r,
                   collegate=Rappresentanza.objects.filter(persona_fisica=r).select_related("persona_giuridica"))


def _casella(request, u):
    r = persona(u)
    esistente = CasellaPec.objects.filter(richiedente__utente=u).order_by("id").first()
    form = moduli.Casella(request.POST or None, instance=esistente)
    esito = None
    if request.method == "POST" and form.is_valid():
        c = form.save(commit=False)
        if not form.cleaned_data.get("password") and esistente:  # campo vuoto = password invariata
            c.password = CasellaPec.objects.get(id=esistente.id).password
        c.richiedente_id = c.richiedente_id or r.id
        c.save()
        if "prova" in request.POST:
            esito = caselle.prova(c)  # login SMTP e IMAP, nessun invio (PEC-R07)
            if esito["ok"]:
                messages.success(request, "Prova riuscita: SMTP e IMAP rispondono.")
            else:
                messages.error(request, f"Prova non riuscita. SMTP: {esito['smtp']}; IMAP: {esito['imap']}")
            return _pagina(request, "casella", moduli.Casella(instance=c), esito=esito)
        messages.success(request, "Casella salvata. Puoi provarla quando vuoi da Impostazioni.")
        return _avanti(request, u)
    return _pagina(request, "casella", form, esito=esito)


def _documenti(request, u):
    r = persona(u)
    form = moduli.Documento(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        blob = archivio.salva(d["file"].read(), tipo_mime=d["file"].content_type or "application/octet-stream",
                              nome_origine=d["tipo"], privato=True, contiene_dati_personali=True)
        DocumentoRichiedente.objects.create(richiedente=r, tipo=d["tipo"], blob=blob, scade_il=d["scade_il"],
                                            caricato_il=datetime.now(timezone.utc))
        messages.success(request, "Documento salvato (file privato, permessi 0600).")
        return _avanti(request, u)
    return _pagina(request, "documenti", form, documenti=r.documenti.order_by("-caricato_il"))


FOTO_DURATA_S = 3600  # FIR-R07: foto non confermate cancellate dopo un'ora


def _foto_temp(r) -> Path:
    cartella = Path(settings.DATI) / "anteprime"
    cartella.mkdir(mode=0o700, parents=True, exist_ok=True)
    limite = datetime.now().timestamp() - FOTO_DURATA_S
    for f in cartella.glob("firma-*-foto"):
        try:
            if f.stat().st_mtime < limite:
                f.unlink()
        except OSError:
            pass
    return cartella / f"firma-{r.id}-foto"


def _risultato(request, r):
    """Firma in anteprima dai parametri: foto caricata (file temporaneo privato) o generatore con seme."""
    q = request.POST if request.method == "POST" else request.GET
    colore = q.get("colore", "blu") if q.get("colore") in ("blu", "nero") else "blu"
    if q.get("origine") == "foto":
        f = _foto_temp(r)
        if not f.exists():
            raise firme.FirmaNonValida("carica prima la foto")
        return firme.da_foto(f.read_bytes(), colore), {"origine": "foto", "colore": colore}
    font = q.get("font") or "mrs-saint-delafield"
    seme = int(q["seme"]) if (q.get("seme") or "").isdigit() else None
    ris, seme = firme.genera(r.denominazione, font, seme, colore)
    return ris, {"origine": "generata", "colore": colore, "font": font, "seme": seme}


@login_required
def anteprima_firma(request):
    """PNG dell'anteprima, servito solo alla sessione del proprietario (FIR-R07), mai salvato."""
    r = persona(utente(request))
    if r is None:
        raise Http404
    try:
        ris, _ = _risultato(request, r)
    except firme.FirmaNonValida:
        raise Http404
    risposta = HttpResponse(ris.png, content_type="image/png")
    risposta["Cache-Control"] = "no-store"
    return risposta


def _firma(request, u):
    r = persona(u)
    ctx = {"avvertenza": firme.AVVERTENZA_GENERATA, "foto": moduli.FirmaFoto(), "generata": moduli.FirmaGenerata(),
           "attiva": firme.attiva(r)}
    if request.method == "POST":
        azione = request.POST.get("azione")
        try:
            if azione == "carica_foto":
                form = moduli.FirmaFoto(request.POST, request.FILES)
                if not form.is_valid():
                    return _pagina(request, "firma", **{**ctx, "foto": form})
                f = _foto_temp(r)
                fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "wb") as out:
                    out.write(request.FILES["foto"].read())
                ris, par = _risultato(request, r)
                return _pagina(request, "firma", **ctx, anteprima=par, avvisi=ris.avvisi)
            if azione == "genera":
                ris, par = _risultato(request, r)
                return _pagina(request, "firma", **ctx, anteprima=par, avvisi=ris.avvisi)
            if azione == "conferma":
                ris, par = _risultato(request, r)
                firme.conferma(r, ris, origine=par["origine"], colore=par["colore"], font=par.get("font"),
                               seme=par.get("seme"))
                _foto_temp(r).unlink(missing_ok=True)  # FIR-R07: l'anteprima si cancella alla conferma
                messages.success(request, "Firma salvata.")
                return _avanti(request, u)
        except firme.FirmaNonValida as e:
            messages.error(request, str(e))
    return _pagina(request, "firma", **ctx)


def _limiti(request, u):
    """Parametro d'istanza: tutti leggono la spiegazione, solo l'amministratore lo cambia."""
    amm = e_amministratore(request)
    giorni = impostazioni.valore("giorni_fra_richieste_per_ente", 7)
    form = moduli.Parametri(request.POST or None if amm else None, initial={"giorni_fra_richieste_per_ente": giorni})
    if request.method == "POST" and (not amm or form.is_valid()):
        r = persona(u)
        with transaction.atomic():
            if amm:
                impostazioni.imposta("giorni_fra_richieste_per_ente",
                                     form.cleaned_data["giorni_fra_richieste_per_ente"], attore=f"utente:{u.id}")
            Richiedente.objects.filter(id=r.id).update(
                dati_personali={**(r.dati_personali or {}), "guidata_completata": True})
        return redirect("web:guidata", passo="fine")
    return _pagina(request, "limiti", form, amministratore=amm, giorni=giorni)
