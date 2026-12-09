# SPDX-License-Identifier: AGPL-3.0-or-later
"""Comandi di M3: «aco pratica», «aco firma», «aco scadenze», «aco eventi» (09 CLI, 12 § 5).

Colla fra argparse e i servizi di aco.pratiche e aco.firme: nessuna regola qui.
"""
import json
from pathlib import Path

from django.conf import settings


def _stampa(x):
    print(json.dumps(x, ensure_ascii=False, indent=2, default=str))


def data_iso(v: str, nome: str = "data"):
    """AAAA-MM-GG dalla riga di comando: ValueError leggibile invece di un traceback."""
    from datetime import date

    try:
        return date.fromisoformat(v)
    except ValueError:
        raise ValueError(f"{nome}: data non valida «{v}», usa AAAA-MM-GG") from None


GIORNI_ESPORTAZIONI = 7  # 10 DLP-R02: le copie in <dati>/esportazioni/ si cancellano dopo 7 giorni


def _pulisci_esportazioni(d: Path) -> None:
    import time

    limite = time.time() - GIORNI_ESPORTAZIONI * 86400
    for f in d.glob("*.zip"):
        if f.stat().st_mtime < limite:
            f.unlink(missing_ok=True)


def _scrivi_privato(out: Path, dati, *, sostituisci: bool) -> None:
    """File 0600 fin dalla creazione (O_EXCL, niente finestra con l'umask); sostituzione atomica se ammessa."""
    import os

    tmp = out.with_name(f".{out.name}.{os.getpid()}.tmp") if sostituisci else out
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        dati(f) if callable(dati) else f.write(dati)
    if sostituisci:
        os.replace(tmp, out)


def _anteprime() -> Path:
    d = settings.DATI / "anteprime"  # cartella dati, mai /tmp (FIR-R07)
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    return d


def _pratica(codice):
    from aco.pratiche.models import Pratica

    p = Pratica.objects.filter(codice=codice.upper()).first()
    if p is None:
        raise SystemExit(f"Pratica non trovata: {codice}")
    return p


def _richiedente(rif):
    from aco.pratiche.models import Richiedente

    q = Richiedente.objects.filter(id=int(rif)) if str(rif).isdigit() else Richiedente.objects.filter(
        codice_fiscale__iexact=rif)
    r = q.first()
    if r is None:
        raise SystemExit(f"Richiedente non trovato: {rif}")
    return r


def aggiungi_parser(sub):
    pr = sub.add_parser("pratica", help="pratica singola: crea, anteprima, approva, invia, riesame (M3)")
    ps = pr.add_subparsers(dest="azione", required=True)
    c = ps.add_parser("crea", help="nuova pratica in bozza")
    c.add_argument("--casella", required=True, help="id o indirizzo della casella PEC (il richiedente è il suo)")
    c.add_argument("--ente", required=True, help="codice IPA del destinatario")
    c.add_argument("--documento", action="append", required=True, help="documento richiesto (ripetibile)")
    c.add_argument("--periodo")
    c.add_argument("--finalita")
    c.add_argument("--ufficio")
    c.add_argument("--pec", help="PEC del destinatario (predefinita: PEC istituzionale IndicePA)")
    c.add_argument("--semplice", action="store_true", help="accesso civico semplice (art. 5 c. 1)")
    a = ps.add_parser("anteprima", help="genera il PDF che partirà e ne stampa lo sha256 (PDF-R02)")
    a.add_argument("codice")
    a.add_argument("--out", help="dove copiare il PDF (predefinito: <dati>/anteprime/)")
    ap = ps.add_parser("approva", help="approva lo sha256 dell'anteprima (T01)")
    ap.add_argument("codice")
    ap.add_argument("--sha256", required=True)
    ap.add_argument("--accoda", action="store_true", help="mette subito in coda (T02)")
    i = ps.add_parser("invia", help="mette in coda la pratica approvata; parte con il job pec_invia")
    i.add_argument("codice")
    m = ps.add_parser("mostra", help="stato, scadenze e messaggi")
    m.add_argument("codice")
    r = ps.add_parser("riesame", help="richiesta di riesame al RPCT (approvazione umana, WF-R05)")
    r.add_argument("codice", nargs="?")
    r.add_argument("--silenzi", action="store_true", help="in blocco per tutte le mancate risposte (D-05)")
    r.add_argument("--campagna", help="con --silenzi: solo questa campagna")
    r.add_argument("--conferma", action="store_true", help="senza: mostra solo cosa farebbe")
    s = ps.add_parser("potere-sostitutivo", help="istanza al titolare del potere sostitutivo (accesso semplice)")
    s.add_argument("codice")
    s.add_argument("--pec", help="PEC del titolare, se nota")
    s.add_argument("--conferma", action="store_true")
    ch = ps.add_parser("chiudi", help="chiusura manuale con esito (T29)")
    ch.add_argument("codice")
    from aco.pratiche.transizioni import ESITI
    rt = ps.add_parser("riprendi-termine", help="fine della sospensione per controinteressati (T14)")
    rt.add_argument("codice")
    rt.add_argument("--fine", help="AAAA-MM-GG indicata dall'ente (predefinito oggi)")
    g = ps.add_parser("garante", help="il RPCT ha chiesto il parere del Garante: S2 + 10 giorni (T22)")
    g.add_argument("codice")
    g.add_argument("--il", help="AAAA-MM-GG della comunicazione (predefinito oggi)")
    z = ps.add_parser("zip", help="ZIP della pratica come prova: PDF, .eml, ricevute, eventi, manifest (10 DLP-R01)")
    z.add_argument("codice", nargs="?", help="codice della pratica (oppure --tutte)")
    z.add_argument("--tutte", action="store_true", help="esportazione in blocco: tutte le pratiche (o di --utente)")
    z.add_argument("--utente", help="con --tutte: solo le pratiche di questo utente (email)")
    z.add_argument("--out", help="file di destinazione (predefinito <dati>/esportazioni/<codice>.zip)")
    ch.add_argument("--esito", required=True, choices=ESITI)
    x = ps.add_parser("correggi-destinatario", help="dopo un errore di invio: nuova PEC e nuovo invio (T08)")
    x.add_argument("codice")
    x.add_argument("--pec", required=True, help="PEC corretta, verificata")
    x.add_argument("--fonte", help="dove è stata verificata (es. URL della sezione Amministrazione trasparente)")
    x = ps.add_parser("riformula", help="dopo la richiesta di chiarimenti: riformulazione approvata (T16)")
    x.add_argument("codice")
    x.add_argument("--testo", help="testo della riformulazione")
    x.add_argument("--file", help="file di testo con la riformulazione (UTF-8)")
    x.add_argument("--conferma", action="store_true", help="senza: mostra solo cosa farebbe")
    x = ps.add_parser("difensore", help="registra il ricorso al difensore civico, solo regioni ed enti locali (T25)")
    x.add_argument("codice")
    x.add_argument("--difensore", help="difensore civico competente (predefinito: recapito dell'ente)")
    x.add_argument("--il", help="AAAA-MM-GG del deposito (predefinito oggi)")
    x.add_argument("--notificato", action="store_true", help="il ricorso è stato notificato all'amministrazione")
    x = ps.add_parser("esito-difensore", help="esito del difensore civico (T26)")
    x.add_argument("codice")
    x.add_argument("--esito", required=True, choices=("fondato", "infondato", "inammissibile"))
    x.add_argument("--il", help="AAAA-MM-GG dell'esito (predefinito oggi)")
    x.add_argument("--nota")
    x = ps.add_parser("segnala-anac", help="prepara la segnalazione ad ANAC (T27): mai inviata in automatico")
    x.add_argument("codici", nargs="+", help="una o più pratiche (cumulativa)")
    x.add_argument("--motivo", required=True,
                   choices=("silenzio_ente_e_rpct", "diniego_non_motivato", "inadempienza_sistema"))
    x.add_argument("--nota")

    f = sub.add_parser("firma", help="firma autografa in immagine (spec 14)")
    fs = f.add_subparsers(dest="azione", required=True)
    fo = fs.add_parser("foto", help="dalla foto della firma su carta")
    fo.add_argument("richiedente", help="id o codice fiscale")
    fo.add_argument("file")
    fo.add_argument("--soglia", type=int, default=0, help="correzione della soglia, da -30 a +30 (FIR-R07)")
    fg = fs.add_parser("genera", help="generata «a penna» dal nome con un font OFL (FIR-R26)")
    fg.add_argument("richiedente")
    fg.add_argument("--font", default="mrs-saint-delafield")
    fg.add_argument("--seme", type=int)
    for x in (fo, fg):
        x.add_argument("--colore", choices=("blu", "nero"), default="blu")
        x.add_argument("--conferma", action="store_true", help="senza: solo anteprima in <dati>/anteprime/")
    fr = fs.add_parser("revoca", help="revoca la firma attiva e ne cancella il file (FIR-R24)")
    fr.add_argument("richiedente")

    sub.add_parser("scadenze", help="controlla le scadenze adesso (lo fa anche il job ogni 15 minuti)")
    ev = sub.add_parser("eventi", help="registro degli eventi")
    evs = ev.add_subparsers(dest="azione", required=True)
    evs.add_parser("rigioca", help="ricostruisce gli stati dagli eventi e li confronta (01 CA-06)")


def esegui(args) -> int:
    if args.comando == "firma":
        return firma(args)
    if args.comando == "scadenze":
        from aco.pratiche import termini

        _stampa(termini.controlla())
        return 0
    if args.comando == "eventi":
        from aco.core.rigioca import rigioca

        esito = rigioca()
        _stampa(esito)
        return 0 if esito["ok"] else 1
    return pratica(args)


def pratica(args) -> int:
    from django.utils import timezone

    from aco.cli.comandi import _casella
    from aco.enti.models import Ente
    from aco.pratiche import pdf as pdf_mod
    from aco.pratiche import seguiti, termini
    from aco.pratiche import transizioni as tr
    from aco.pratiche.models import Pratica
    from aco.pratiche.servizi import crea_pratica

    attore = "utente:cli"
    try:
        if args.azione == "crea":
            casella = _casella(args.casella)
            ente = Ente.objects.filter(codice_ipa=args.ente).first()
            if ente is None:
                raise SystemExit(f"Ente non trovato: {args.ente} (aco enti aggiorna)")
            pec = args.pec or ente.pec_istituzionale
            if not pec:
                raise SystemExit(f"{ente.codice_ipa}: nessuna PEC in IndicePA, indicala con --pec")
            tipo = "semplice" if args.semplice else "generalizzato"
            tv = pdf_mod.template_versione(seguiti.TIPO_TEMPLATE[tipo])
            p = crea_pratica(ente=ente, richiedente=casella.richiedente, casella=casella, template_versione=tv,
                             tipo_accesso=tipo, oggetto=f"Richiesta di accesso civico {tipo}",
                             variabili={"documenti": args.documento, "periodo": args.periodo,
                                        "finalita": args.finalita, "ufficio": args.ufficio},
                             pec_destinatario=pec, attore=attore,
                             motivo_instradamento="manuale" if args.pec else "pec IndicePA")
            print(p.codice)
            return 0
        p = _pratica(args.codice) if getattr(args, "codice", None) else None
        if args.azione in ("correggi-destinatario", "riformula", "difensore", "esito-difensore", "segnala-anac"):
            return _lacune(args, p, attore)
        if args.azione == "anteprima":
            g = seguiti.anteprima(p)
            from aco.core import archivio

            out = Path(args.out) if args.out else _anteprime() / f"{p.codice}.pdf"
            if args.out and settings.DATI.resolve() not in out.resolve().parents:
                print(f"Avviso: {out} è fuori dalla cartella dati e contiene dati personali (anche il documento "
                      "d'identità); non verrà cancellato all'approvazione")
            out.write_bytes(archivio.leggi(g.blob.sha256))
            _stampa({"pdf": str(out), "sha256": g.blob.sha256, "pagine": g.pagine, "firma": bool(g.firma_sha256),
                     "approva": f"aco pratica approva {p.codice} --sha256 {g.blob.sha256}"})
            return 0
        if args.azione == "approva":
            seguiti.approva(p, args.sha256, attore=attore)
            (_anteprime() / f"{p.codice}.pdf").unlink(missing_ok=True)  # come la firma (FIR-R07)
            if args.accoda:
                seguiti.accoda(p)
            p.refresh_from_db()
            print(f"{p.codice}: {p.stato}")
            return 0
        if args.azione == "invia":
            m = seguiti.accoda(p)
            print(f"{p.codice}: in coda (messaggio {m.id}); parte con «aco pec invia» o con il job pec_invia")
            return 0
        if args.azione == "mostra":
            _stampa({"codice": p.codice, "stato": p.stato, "esito": p.esito, "esito_parziale": p.esito_parziale,
                     "ente": p.ente.codice_ipa, "pec": p.pec_destinatario, "pdf_sha256": p.pdf_blob_id,
                     "consegna": p.data_consegna, "scadenze": termini.riepilogo(p),
                     "messaggi": list(p.messaggi.order_by("id").values("id", "direzione", "tipo", "stato_pec", "a"))})
            return 0
        if args.azione == "riesame":
            if args.silenzi:
                q = seguiti.silenzi_da_riesaminare(Pratica.objects.all())
                if args.campagna:
                    q = q.filter(campagna__codice=args.campagna)
                if not args.conferma:
                    _stampa({"da_confermare": [x.codice for x in q], "totale": q.count(),
                             "conferma": "ripeti con --conferma"})
                    return 0
                _stampa(seguiti.riesame_in_blocco(list(q), attore=attore))
                return 0
            if not p:
                raise SystemExit("indica il codice della pratica o --silenzi")
            if not args.conferma:
                print(f"{p.codice}: riesame verso {seguiti.destinatario_rpct(p)[0]}; ripeti con --conferma")
                return 0
            m = seguiti.riesame(p, attore=attore)
            print(f"{p.codice}: riesame in coda (messaggio {m.id})")
            return 0
        if args.azione == "potere-sostitutivo":
            if not args.conferma:
                print(f"{p.codice}: istanza al titolare del potere sostitutivo; ripeti con --conferma")
                return 0
            m = seguiti.potere_sostitutivo(p, attore=attore, destinatario=args.pec)
            print(f"{p.codice}: istanza in coda (messaggio {m.id})")
            return 0
        if args.azione in ("riprendi-termine", "garante"):
            from aco.pratiche import manuali

            try:
                fine = data_iso(args.fine, "--fine") if getattr(args, "fine", None) else None
                il = data_iso(args.il, "--il") if getattr(args, "il", None) else None
            except ValueError as e:
                print(f"Errore: {e}")
                return 1
            if args.azione == "riprendi-termine":
                manuali.riprendi_termine(p, fine, attore=attore)
            else:
                manuali.garante_sentito(p, il, attore=attore)
            _stampa({"codice": p.codice, "stato": p.stato, "scadenze": termini.riepilogo(p)})
            return 0
        if args.azione == "zip":
            from aco.pratiche import esporta

            if bool(args.tutte) == bool(p):
                print("Errore: indica il codice della pratica oppure --tutte")
                return 1
            cartella = settings.DATI / "esportazioni"
            nome = f"{p.codice}.zip" if p else "pratiche.zip"
            out = Path(args.out) if args.out else cartella / nome
            if args.out and out.exists():
                print(f"Errore: {out} esiste già; scegli un altro file")
                return 1
            if not args.out:
                cartella.mkdir(mode=0o700, parents=True, exist_ok=True)
                cartella.chmod(0o700)
                _pulisci_esportazioni(cartella)
            elif settings.DATI.resolve() not in out.resolve().parents:
                print(f"Avviso: {out} è fuori dalla cartella dati, contiene dati personali e non verrà cancellato")
            if args.tutte:  # DLP-R01 in blocco: scritto a pezzi, mai tutto in memoria
                from aco.api.letture import _ambito_pratiche
                from aco.cli.m4 import _utente

                q = _ambito_pratiche(_utente(args.utente)) if args.utente else Pratica.objects.all()
                _scrivi_privato(out, lambda f: esporta.zip_in_blocco(q.order_by("id").iterator(), f, attore=attore),
                                sostituisci=not args.out)
            else:
                _scrivi_privato(out, esporta.zip_pratica(p, attore=attore), sostituisci=not args.out)  # DLP-R02
            print(out)
            return 0
        if args.azione == "chiudi":
            tr.transita(p, "chiusa", "chiusura_manuale", attore=attore, esito=args.esito, chiusa_il=timezone.now())
            print(f"{p.codice}: chiusa ({args.esito})")
            return 0
    except (seguiti.NonAmmesso, pdf_mod.ViaNonValida, tr.TransizioneNonAmmessa) as e:
        print(f"Errore: {e}")
        return 1
    return 1


def _lacune(args, p, attore) -> int:
    """T08, T16, T25, T26, T27: stessi servizi della web (aco.pratiche.manuali, aco.pratiche.segnalazioni)."""
    from aco.pratiche import manuali, segnalazioni, termini

    try:
        il = data_iso(args.il, "--il") if getattr(args, "il", None) else None
    except ValueError as e:
        print(f"Errore: {e}")
        return 1
    if args.azione == "correggi-destinatario":
        m = manuali.correggi_destinatario(p, args.pec, attore=attore, fonte=args.fonte)
        print(f"{p.codice}: in coda verso {m.a} (messaggio {m.id}, tentativo {m.tentativo})")
    elif args.azione == "riformula":
        testo = Path(args.file).read_text(encoding="utf-8") if args.file else (args.testo or "")
        if not args.conferma:
            print(f"{p.codice}: riformulazione verso {p.pec_destinatario} ({len(testo)} caratteri); "
                  "ripeti con --conferma")
            return 0
        m = manuali.riformula(p, testo, attore=attore)
        print(f"{p.codice}: riformulazione in coda (messaggio {m.id})")
    elif args.azione == "difensore":
        s = manuali.difensore_civico(p, attore=attore, difensore=args.difensore, il=il, notificato=args.notificato)
        print(f"{p.codice}: difensore civico registrato, pronuncia attesa entro il {s.scade_il:%d/%m/%Y}")
    elif args.azione == "esito-difensore":
        manuali.esito_difensore(p, args.esito, attore=attore, il=il, nota=args.nota)
        _stampa({"codice": p.codice, "stato": "escalation_da_decidere", "scadenze": termini.riepilogo(p)})
    else:
        from aco.pratiche.models import Pratica

        pratiche = [_pratica(c) for c in args.codici]
        try:
            codice = segnalazioni.prepara(pratiche, args.motivo, attore=attore, nota=args.nota)
        except segnalazioni.NonAmmessa as e:
            print(f"Errore: {e}")
            return 1
        segnate = list(Pratica.objects.filter(segnalazione_riferimento=codice).values_list("codice", flat=True))
        print(f"Segnalazione {codice} preparata per {', '.join(segnate)}: non parte da sola (03 § 8)")
    return 0


def firma(args) -> int:
    from aco import firme

    r = _richiedente(args.richiedente)
    if args.azione == "revoca":
        print(f"Firme revocate: {firme.revoca(r)}")
        return 0
    try:
        if args.azione == "foto":
            ris, extra = firme.da_foto(Path(args.file).read_bytes(), args.colore, args.soglia), {}
            origine = "foto"
        else:
            ris, seme = firme.genera(r.denominazione, args.font, args.seme, args.colore)
            extra, origine = {"font": args.font, "seme": seme}, "generata"
    except firme.FirmaNonValida as e:
        print(f"Errore: {e}")
        return 1
    if origine == "generata":
        print(firme.AVVERTENZA_GENERATA)  # FIR-R27, sempre prima della conferma
    for a in ris.avvisi:
        print(f"Avviso: {a}")
    if not args.conferma:
        out = _anteprime() / f"firma-{r.id}.png"
        out.write_bytes(ris.png)
        print(f"Anteprima: {out}. Per salvarla ripeti con --conferma"
              + (f" --seme {extra['seme']}" if origine == "generata" else ""))
        return 0
    f = firme.conferma(r, ris, origine=origine, colore=args.colore, **extra)
    for vecchia in _anteprime().glob(f"firma-{r.id}.png"):
        vecchia.unlink()  # FIR-R07: l'anteprima si cancella alla conferma
    print(f"Firma {f.id} confermata ({origine})")
    return 0
