# SPDX-License-Identifier: AGPL-3.0-or-later
"""«aco richiedente» e «aco casella» (09 CLI, #14): le stesse cose della procedura guidata web.

Colla: la validazione è quella dei moduli Django della web (aco.web.moduli), il salvataggio dei file
quello dell'archivio. La password della casella non si passa mai come argomento (si vedrebbe in ``ps``
e nella cronologia della shell): si legge da ``ACO_PEC_PASSWORD``, da stdin o con ``getpass``.
"""
import getpass
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

COMANDI = {"richiedente", "casella"}
_CAMPI_CASELLA = ("indirizzo", "utente", "smtp_host", "smtp_porta", "smtp_tls", "imap_host", "imap_porta",
                  "imap_tls", "max_per_giorno", "ruolo", "preset")


def aggiungi_parser(sub):
    r = sub.add_parser("richiedente", help="profili dei richiedenti (10 § 1bis)")
    r.add_argument("--utente", help="email dell'utente (predefinito: l'unico utente locale)")
    rs = r.add_subparsers(dest="azione", required=True)
    rs.add_parser("elenco", help="richiedenti dell'utente con documenti e firma")
    x = rs.add_parser("crea", help="persona fisica (anagrafica della procedura guidata)")
    x.add_argument("--denominazione", required=True, help="nome e cognome")
    x.add_argument("--codice-fiscale", required=True)
    x.add_argument("--residenza", required=True)
    x.add_argument("--luogo-nascita")
    x.add_argument("--data-nascita", help="AAAA-MM-GG")
    x.add_argument("--luogo", help="luogo della firma")
    x.add_argument("--nome-pubblico")
    x = rs.add_parser("organizzazione", help="persona giuridica rappresentata da una persona fisica (10 RAP-R01)")
    x.add_argument("--persona", help="id o codice fiscale della persona fisica (predefinito: l'unica dell'utente)")
    x.add_argument("--denominazione", required=True, help="es. Associazione Hermes")
    x.add_argument("--codice-fiscale", required=True, help="codice fiscale o partita IVA dell'organizzazione")
    x.add_argument("--sede", required=True, help="sede legale")
    x.add_argument("--rapporto", default="legale_rappresentante",
                   choices=("legale_rappresentante", "delegato", "socio", "dipendente"))
    x.add_argument("--documento", help="visura, statuto o delega (PDF), allegato al PDF della richiesta")
    x = rs.add_parser("documento", help="carica il documento d'identità (blob privato 0600)")
    x.add_argument("richiedente", help="id o codice fiscale")
    x.add_argument("file")
    x.add_argument("--tipo", default="carta_identita", choices=("carta_identita", "passaporto", "patente"))
    x.add_argument("--scade-il", required=True, help="AAAA-MM-GG")

    c = sub.add_parser("casella", help="caselle PEC (02 § 2, 10 § 2)")
    c.add_argument("--utente")
    cs = c.add_subparsers(dest="azione", required=True)
    for nome, aiuto in (("aggiungi", "nuova casella del richiedente"), ("modifica", "cambia i parametri")):
        x = cs.add_parser(nome, help=aiuto)
        if nome == "aggiungi":
            x.add_argument("--richiedente", help="id o codice fiscale (predefinito: l'unico dell'utente)")
            x.add_argument("indirizzo")
            x.add_argument("--smtp-host", required=True)
            x.add_argument("--imap-host", required=True)
        else:
            x.add_argument("casella", help="id o indirizzo")
            x.add_argument("--smtp-host")
            x.add_argument("--imap-host")
        x.add_argument("--utente-pec", dest="utente_pec", help="nome utente (predefinito: l'indirizzo)")
        x.add_argument("--smtp-porta", type=int)
        x.add_argument("--imap-porta", type=int)
        x.add_argument("--smtp-tls", choices=("ssl", "starttls"))
        x.add_argument("--imap-tls", choices=("ssl", "starttls"))
        x.add_argument("--max-per-giorno", type=int)
        x.add_argument("--ruolo", choices=("invio", "ricezione", "invio_ricezione"),
                       help="ruolo della casella (02 PEC-R03f); predefinito invio_ricezione")
        x.add_argument("--preset", help="id di config/preset-pec.yaml: tetto della taratura (02 PEC-R05c, PEC-R05d)")
        x.add_argument("--domicilio-digitale", action="store_true", help="è il domicilio digitale INAD/INI-PEC")
        x.add_argument("--password-da-stdin", action="store_true",
                       help="legge la password da stdin (altrimenti ACO_PEC_PASSWORD o richiesta a terminale)")
        x.add_argument("--prova", action="store_true", help="dopo il salvataggio prova SMTP e IMAP, senza invii")
    x = cs.add_parser("dismetti", help="nessun nuovo invio; le risposte si leggono ancora (10 § 2)")
    x.add_argument("casella")


def esegui(args) -> int:
    from aco.cli.m4 import _utente

    u = _utente(args.utente)
    return _richiedente(args, u) if args.comando == "richiedente" else _casella(args, u)


def _errori(form) -> int:
    for campo, errori in form.errors.items():
        print(f"Errore{'' if campo == '__all__' else ' ' + campo}: {'; '.join(errori)}")
    return 1


def _di(u, rif):
    from aco.pratiche.models import Richiedente

    q = Richiedente.objects.filter(utente=u)
    if rif is None:
        if q.count() != 1:
            raise SystemExit("indica --richiedente (id o codice fiscale)")
        return q.first()
    # prima il codice fiscale: quello di un'organizzazione è di 11 cifre e non va letto come id
    r = q.filter(codice_fiscale__iexact=str(rif)).first() or (q.filter(id=int(rif)).first() if str(rif).isdigit()
                                                               else None)
    if r is None:
        raise SystemExit(f"Richiedente non trovato: {rif}")
    return r


def _richiedente(args, u) -> int:
    from django.core.files.uploadedfile import SimpleUploadedFile

    from aco.core import archivio
    from aco.pratiche.models import DocumentoRichiedente, FirmaAutografa, Richiedente
    from aco.web import moduli

    ora = datetime.now(timezone.utc)
    if args.azione == "elenco":
        for r in Richiedente.objects.filter(utente=u).order_by("id"):
            firma = FirmaAutografa.objects.filter(richiedente=r, revocata_il__isnull=True,
                                                  confermata_il__isnull=False).exists()
            docs = ", ".join(f"{d.tipo} fino al {d.scade_il}" for d in r.documenti.order_by("-caricato_il"))
            print(f"{r.id}\t{r.tipo}\t{r.denominazione}\tfirma {'sì' if firma else 'no'}\tdocumenti: {docs or '-'}")
        return 0
    if args.azione == "crea":
        form = moduli.Anagrafica({"denominazione": args.denominazione, "codice_fiscale": args.codice_fiscale,
                                  "residenza": args.residenza, "luogo_nascita": args.luogo_nascita or "",
                                  "data_nascita": args.data_nascita or "", "luogo": args.luogo or "",
                                  "nome_pubblico": args.nome_pubblico or ""})
        if not form.is_valid():
            return _errori(form)
        d = dict(form.cleaned_data)
        if Richiedente.objects.filter(codice_fiscale=d["codice_fiscale"]).exists():
            print("Errore: codice fiscale già presente")
            return 1
        if d.get("data_nascita"):
            d["data_nascita"] = d["data_nascita"].isoformat()
        base = {"denominazione": d.pop("denominazione"), "codice_fiscale": d.pop("codice_fiscale"),
                "nome_pubblico": d.pop("nome_pubblico") or None}
        r = Richiedente.objects.create(utente=u, tipo="persona_fisica", creato_il=ora,
                                       dati_personali={k: v for k, v in d.items() if v}, **base)
        print(f"Richiedente {r.id}: {r.denominazione}")
        return 0
    if args.azione == "organizzazione":
        return _organizzazione(args, u, ora)
    r = _di(u, args.richiedente)
    f = Path(args.file)
    caricato = SimpleUploadedFile(f.name, f.read_bytes())
    form = moduli.Documento({"tipo": args.tipo, "scade_il": args.scade_il}, {"file": caricato})
    if not form.is_valid():
        return _errori(form)
    d = form.cleaned_data
    blob = archivio.salva(f.read_bytes(), tipo_mime="application/pdf" if f.suffix.lower() == ".pdf" else "image/"
                          + (f.suffix.lower().lstrip(".").replace("jpg", "jpeg") or "jpeg"),
                          nome_origine=d["tipo"], privato=True, contiene_dati_personali=True)
    doc = DocumentoRichiedente.objects.create(richiedente=r, tipo=d["tipo"], blob=blob, scade_il=d["scade_il"],
                                              caricato_il=ora)
    print(f"Documento {doc.id} salvato (blob privato {blob.sha256[:12]}…)")
    return 0


def _password(args) -> str:
    if args.password_da_stdin:
        return sys.stdin.readline().rstrip("\n")
    if os.environ.get("ACO_PEC_PASSWORD"):
        return os.environ["ACO_PEC_PASSWORD"]
    if sys.stdin.isatty():
        return getpass.getpass("Password della casella (vuota = invariata): ")
    return ""


def _casella(args, u) -> int:
    from aco.cli.comandi import _casella as trova
    from aco.pec import caselle
    from aco.pratiche.models import CasellaPec
    from aco.web import moduli

    if args.azione == "dismetti":
        c = trova(args.casella)
        if c.richiedente.utente_id != u.id:
            raise SystemExit("Casella non trovata")
        caselle.cambia_stato(c, "dismessa", None, attore=f"utente:{u.id}", dettaglio="dismessa da CLI")
        print(f"{c.indirizzo}: dismessa")
        return 0
    if args.azione == "aggiungi":
        r, istanza = _di(u, args.richiedente), None
        iniziali = {"indirizzo": args.indirizzo, "utente": args.indirizzo, "smtp_porta": 465, "imap_porta": 993,
                    "smtp_tls": "ssl", "imap_tls": "ssl", "max_per_giorno": 150, "ruolo": "invio_ricezione"}
    else:
        istanza = trova(args.casella)
        if istanza.richiedente.utente_id != u.id:
            raise SystemExit("Casella non trovata")
        r = istanza.richiedente
        iniziali = {k: getattr(istanza, k) for k in _CAMPI_CASELLA}
        iniziali["e_domicilio_digitale"] = istanza.e_domicilio_digitale
    nuovi = {"utente": args.utente_pec, "smtp_host": args.smtp_host, "imap_host": args.imap_host,
             "smtp_porta": args.smtp_porta, "imap_porta": args.imap_porta, "smtp_tls": args.smtp_tls,
             "imap_tls": args.imap_tls, "max_per_giorno": args.max_per_giorno, "ruolo": args.ruolo,
             "preset": args.preset}
    dati = {**iniziali, **{k: v for k, v in nuovi.items() if v is not None}, "password": _password(args)}
    if args.domicilio_digitale:
        dati["e_domicilio_digitale"] = True
    form = moduli.Casella({k: v for k, v in dati.items() if v not in (None, False)}, instance=istanza)
    if not form.is_valid():
        return _errori(form)
    c = form.save(commit=False)
    if not form.cleaned_data.get("password") and istanza:
        c.password = CasellaPec.objects.get(id=istanza.id).password  # vuota = invariata, come nella web
    c.richiedente_id = r.id
    c.save()
    print(f"Casella {c.id}: {c.indirizzo} ({c.stato})")
    if args.prova:
        esito = caselle.prova(c)  # login SMTP e IMAP, nessun invio (PEC-R07)
        print(f"Prova: {'riuscita' if esito['ok'] else 'non riuscita'} · SMTP {esito['smtp']} · IMAP {esito['imap']}")
        return 0 if esito["ok"] else 1
    return 0


def _organizzazione(args, u, ora) -> int:
    """Come il passo «organizzazione» della procedura guidata (aco.web.guidata): persona giuridica e
    rappresentanza; la casella PEC dell'organizzazione si aggiunge poi con «aco casella aggiungi --richiedente»."""
    from datetime import date

    from django.db import transaction

    from aco.core import archivio
    from aco.pratiche.models import Rappresentanza, Richiedente
    from aco.web import moduli

    form = moduli.PersonaGiuridica({"denominazione": args.denominazione, "codice_fiscale": args.codice_fiscale,
                                    "sede": args.sede, "rapporto": args.rapporto})
    if not form.is_valid():
        return _errori(form)
    d = form.cleaned_data
    pf = _di(u, args.persona) if args.persona else Richiedente.objects.filter(
        utente=u, tipo="persona_fisica").order_by("id").first()
    if pf is None or pf.tipo != "persona_fisica":
        raise SystemExit("serve una persona fisica: «aco richiedente crea» o --persona")
    blob = None
    if args.documento:
        blob = archivio.salva(Path(args.documento).read_bytes(), tipo_mime="application/pdf",
                              nome_origine="delega", privato=True, contiene_dati_personali=True)
    with transaction.atomic():
        pg, _ = Richiedente.objects.get_or_create(
            codice_fiscale=d["codice_fiscale"],
            defaults={"utente": u, "tipo": "persona_giuridica", "denominazione": d["denominazione"],
                      "dati_personali": {"sede": d["sede"]}, "creato_il": ora})
        if pg.utente_id != u.id or pg.tipo != "persona_giuridica":
            print("Errore: codice fiscale già registrato sull'istanza (chiedi all'amministratore)")
            return 1
        rap = Rappresentanza.objects.filter(persona_fisica=pf, persona_giuridica=pg).first()
        if rap:  # stessa organizzazione: si aggiorna, niente doppioni (come la web)
            rap.rapporto, rap.documento_blob = d["rapporto"], blob or rap.documento_blob
            rap.save(update_fields=["rapporto", "documento_blob"])
        else:
            Rappresentanza.objects.create(persona_fisica=pf, persona_giuridica=pg, rapporto=d["rapporto"],
                                          documento_blob=blob, valido_dal=date.today())
    print(f"Richiedente {pg.id}: {pg.denominazione}, {d['rapporto'].replace('_', ' ')} {pf.denominazione}")
    return 0
