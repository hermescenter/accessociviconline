# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pubblicazione dei documenti ricevuti nelle campagne pubbliche, con oscuramento (spec 15, minimo attuato).

Si cercano i **valori noti** del richiedente (15 § 1bis), non «dati personali qualsiasi»: denominazione e nomi
(con le varianti: ordine inverso, iniziale e cognome, accenti e apostrofi), codice fiscale, dati del profilo,
caselle PEC, più le forme fisse (email, codice fiscale, IBAN, telefono) di ``aco.risposte.oscura``.

- testo (corpo del messaggio, file di testo): sostituzione con etichette («[richiedente]», «[email]»...);
- PDF con testo: **PyMuPDF** toglie davvero il testo sotto i riquadri (``add_redact_annot`` + ``apply_redactions``),
  poi ``scrub`` di metadati, allegati incorporati, JavaScript e link (ANO-R13);
- controllo finale indipendente (ANO-R11, R14): il risultato si rilegge con PyMuPDF **e** pypdf e si cercano di nuovo
  tutti i valori del dizionario; uno solo trovato = ``fallito``, il file non si pubblica;
- scansioni, PDF senza testo o cifrati, office, zip, email allegate: ``non_pubblicabile`` (ANO-R15, R17), finché non
  ci sono la pipeline delle scansioni (15 § 4bis) o l'oscuramento a mano;
- **nessuna pubblicazione automatica** (ANO-R01, 15 § 6): l'oscuramento produce una proposta (``proposto``); la
  rende pubblica solo una persona dalla coda web «Pubblicazione», dopo aver visto originale e copia oscurata.

Si pubblica solo la copia oscurata, con il nome rinominato (``documento-N.pdf``, ANO-R02, R28); l'originale resta
privato. Il registro degli oscuramenti (ANO-R19) ha regole e occorrenze, mai il testo oscurato.
"""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import datetime, timezone

from django.db import transaction

from aco.core import archivio, eventi
from aco.pratiche.models import CasellaPec, DocumentoRicevuto, MessaggioPec, Rappresentanza, TestoDocumento
from aco.risposte.oscura import FORME

VERSIONE = "oscura-minimo-1"
ETICHETTA = {"nome": "[richiedente]", "codice_fiscale": "[codice fiscale]", "pec": "[email]", "profilo": "[oscurato]",
             "aggiunta": "[oscurato]", "EMAIL": "[email]", "CODICE_FISCALE": "[codice fiscale]", "IBAN": "[IBAN]",
             "TELEFONO": "[telefono]"}
_VOCALI = {"a": "aàáâä", "e": "eèéêë", "i": "iìíîï", "o": "oòóôö", "u": "uùúûü"}
_TESTUALI = ("corpo", "testo", "html")


class NonPubblicabile(Exception):
    pass


# ---------------------------------------------------------------- dizionario dei valori noti (15 § 3.2)

def _persone(richiedente) -> list:
    """Il richiedente e chi lo rappresenta (o chi rappresenta): i loro dati vanno tutti oscurati."""
    from django.db.models import Q

    altri = Rappresentanza.objects.filter(Q(persona_giuridica=richiedente) | Q(persona_fisica=richiedente))
    persone = [richiedente]
    for r in altri.select_related("persona_fisica", "persona_giuridica"):
        for x in (r.persona_fisica, r.persona_giuridica):
            if x.id not in {p.id for p in persone}:
                persone.append(x)
    return persone


def _varianti_nome(nome: str) -> list[str]:
    parti = nome.split()
    v = [nome]
    if len(parti) >= 2:
        v += [" ".join(parti[1:] + parti[:1]), f"{parti[0][0]}. {' '.join(parti[1:])}"]
    return v


def dizionario(richiedente, *, aggiunte=()) -> list[tuple[str, str]]:
    """(categoria, valore) da cercare: denominazioni con varianti, codici fiscali, profilo, caselle; più le parole
    aggiunte da chi rivede (15 § 6). Ordinati dal più lungo, così «Mario Rossi» vince su «Rossi»."""
    voci: dict[str, str] = {}
    for p in _persone(richiedente):
        if p.denominazione and p.denominazione != p.nome_pubblico:
            for v in _varianti_nome(p.denominazione.strip()):
                voci.setdefault(v, "nome")
        if p.codice_fiscale:
            voci.setdefault(p.codice_fiscale.strip(), "codice_fiscale")
        for k, x in (p.dati_personali or {}).items():
            if isinstance(x, str) and len(x.strip()) >= 4 and k not in ("solo_persona", "guidata_completata"):
                voci.setdefault(x.strip(), "profilo")
        for c in CasellaPec.objects.filter(richiedente=p).values_list("indirizzo", flat=True):
            voci.setdefault(c, "pec")
    for a in aggiunte:
        if a and len(a.strip()) >= 3:
            voci.setdefault(a.strip(), "aggiunta")
    return [(cat, val) for val, cat in sorted(voci.items(), key=lambda kv: (-len(kv[0]), kv[0]))]


def _schema(valore: str) -> str:
    """Regex di un valore: maiuscole e accenti ignorati, spazi flessibili, apostrofi dritti o tipografici."""
    out = []
    for ch in valore:
        b = unicodedata.normalize("NFKD", ch)[0].lower()
        if ch.isspace():
            out.append(r"\s+")
        elif ch in "'’":
            out.append(r"['’ ]?")
        elif b in _VOCALI:
            out.append(f"[{_VOCALI[b]}{_VOCALI[b].upper()}]")
        else:
            out.append(re.escape(ch))
    return "".join(out)


def _regole(diz) -> list[tuple[str, re.Pattern]]:
    r = [(cat, re.compile(r"(?<![\w@.])" + _schema(val) + r"(?![\w@])", re.I)) for cat, val in diz]
    return r + list(FORME)


def corrispondenze(testo: str, diz) -> list[tuple[str, int, int]]:
    """(categoria, inizio, fine) non sovrapposte, prima le regole del dizionario (dalla più lunga), poi le forme."""
    prese: list[tuple[str, int, int]] = []
    for cat, rx in _regole(diz):
        for m in rx.finditer(testo):
            if m.end() > m.start() and not any(a < m.end() and m.start() < b for _, a, b in prese):
                prese.append((cat, m.start(), m.end()))
    return sorted(prese, key=lambda x: x[1])


def oscura_testo(testo: str, diz) -> tuple[str, dict]:
    out, conta, pos = [], {}, 0
    for cat, a, b in corrispondenze(testo, diz):
        out += [testo[pos:a], ETICHETTA.get(cat, "[oscurato]")]
        conta[cat] = conta.get(cat, 0) + 1
        pos = b
    return "".join(out) + testo[pos:], conta


def _piatto(t: str) -> str:
    t = unicodedata.normalize("NFKD", t)
    return re.sub(r"\s+", "", "".join(c for c in t if not unicodedata.combining(c))).lower().replace("’", "'")


def fughe(testo: str, diz) -> list[str]:
    """Controllo finale (ANO-R11): categorie dei valori noti ancora presenti (senza spazi, accenti e maiuscole)."""
    t = _piatto(testo)
    return sorted({cat for cat, val in diz if len(_piatto(val)) >= 4 and _piatto(val) in t})


# ---------------------------------------------------------------- PDF (15 § 4, PyMuPDF)

def _testo_pdf(dati: bytes) -> tuple[str, str]:
    """Testo con due librerie diverse (ANO-R14): PyMuPDF e pypdf."""
    import pymupdf
    from pypdf import PdfReader

    with pymupdf.open(stream=dati, filetype="pdf") as d:
        a = "\n".join(p.get_text() for p in d)
    try:
        b = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(dati)).pages)
    except Exception:  # noqa: BLE001 — pypdf che non legge il risultato: si considera il solo testo di PyMuPDF
        b = ""
    return a, b


def oscura_pdf(dati: bytes, diz) -> tuple[bytes | None, str, dict, str | None]:
    """(pdf oscurato, stato, occorrenze, motivo). Stato ``proposto``, ``fallito`` o ``non_pubblicabile``."""
    try:
        import pymupdf
    except ImportError:
        return None, "non_pubblicabile", {}, "PyMuPDF non installato"
    try:
        doc = pymupdf.open(stream=dati, filetype="pdf")
    except Exception as e:  # noqa: BLE001
        return None, "non_pubblicabile", {}, f"PDF non apribile ({type(e).__name__})"
    with doc:
        if doc.needs_pass or doc.is_encrypted:
            return None, "non_pubblicabile", {}, "PDF protetto da password (ANO-R15)"
        conta: dict[str, int] = {}
        for pagina in doc:
            testo = pagina.get_text()
            if len(testo.strip()) < 20:
                return None, "non_pubblicabile", {}, (f"pagina {pagina.number + 1} senza testo (scansione): "
                                                      "serve l'oscuramento a mano (ANO-R15)")
            for cat, a, b in corrispondenze(testo, diz):
                frammento = testo[a:b]
                quads = pagina.search_for(frammento, quads=True)
                if not quads and re.search(r"\s", frammento):  # il valore va a capo: riquadri parola per parola
                    quads = [q for parola in frammento.split() for q in pagina.search_for(parola, quads=True)]
                for q in quads:
                    pagina.add_redact_annot(q, fill=(0, 0, 0))
                conta[cat] = conta.get(cat, 0) + 1
            pagina.apply_redactions()
        doc.scrub()
        uscita = doc.tobytes(garbage=4, deflate=True, clean=True)
    a, b = _testo_pdf(uscita)
    resta = sorted(set(fughe(a, diz)) | set(fughe(b, diz)))
    if resta:
        return uscita, "fallito", conta, f"dopo l'oscuramento il testo contiene ancora: {', '.join(resta)} (ANO-R14)"
    return uscita, "proposto", conta, None


# ---------------------------------------------------------------- proposta per un messaggio

def _pubblica_campagna(m: MessaggioPec) -> bool:
    p = m.pratica
    return bool(p and p.campagna_id and p.campagna.pubblica)


def _oscura(r: TestoDocumento, diz) -> tuple[bytes | None, str, dict, str | None, str]:
    """(contenuto oscurato, stato, occorrenze, motivo, estensione pubblica)."""
    if r.percorso == "corpo" or r.metodo in _TESTUALI:
        testo = archivio.leggi(r.testo_blob_id).decode("utf-8") if r.testo_blob_id else ""
        if not testo.strip():
            return None, "non_pubblicabile", {}, "senza testo", "txt"
        nuovo, conta = oscura_testo(testo, diz)
        resta = fughe(nuovo, diz)
        if resta:
            return nuovo.encode(), "fallito", conta, f"restano: {', '.join(resta)}", "txt"
        return nuovo.encode("utf-8"), "proposto", conta, None, "txt"
    if r.metodo == "pdf" and r.esito == "ok" and r.blob_id:
        dati, stato, conta, motivo = oscura_pdf(archivio.leggi(r.blob_id), diz)
        return dati, stato, conta, motivo, "pdf"
    if r.metodo == "ocr" or (r.metodo == "pdf" and r.esito in ("vuoto", "ocr_non_disponibile")):
        motivo = "scansione o PDF senza testo: serve l'oscuramento a mano (15 § 4bis, ANO-R15)"
    elif r.metodo == "pdf":
        motivo = f"PDF non leggibile ({r.esito}, ANO-R15)"
    else:
        motivo = f"formato senza trattamento testato ({r.metodo}, ANO-R17)"
    return None, "non_pubblicabile", {}, motivo, "bin"


def prepara_messaggio(m: MessaggioPec, *, aggiunte=()) -> list[DocumentoRicevuto]:
    """Per ogni file di una risposta in una campagna pubblica: copia oscurata e proposta (mai pubblica da sola).
    Idempotente: un file già trattato non si ripete (``ripeti`` per ricalcolarlo con parole aggiunte)."""
    from aco.risposte import documenti

    if m.direzione != "entrata" or not _pubblica_campagna(m):
        return []
    documenti.del_messaggio(m)  # registra i file se non ci sono ancora
    p = m.pratica
    diz = dizionario(p.richiedente, aggiunte=aggiunte)
    fatti = []
    for r in TestoDocumento.objects.filter(messaggio=m).order_by("numero"):
        if r.esito == "contenitore" or DocumentoRicevuto.objects.filter(messaggio=m, documento=r).exists():
            continue
        fatti.append(_salva(m, r, diz, nuovo=None))
    return fatti


def _salva(m, r, diz, *, nuovo: DocumentoRicevuto | None, attore: str = "sistema") -> DocumentoRicevuto:
    dati, stato, conta, motivo, est = _oscura(r, diz)
    p = m.pratica
    blob_o = archivio.salva(dati, tipo_mime="application/pdf" if est == "pdf" else "text/plain",
                            nome_origine=f"oscurato-{r.numero}.{est}", privato=True) if dati else None
    originale = r.blob_id or (archivio.salva((archivio.leggi(r.testo_blob_id) if r.testo_blob_id else b""),
                                             tipo_mime="text/plain", privato=True,
                                             contiene_dati_personali=True).sha256)
    registro = {"versione": VERSIONE, "occorrenze": conta, "motivo": motivo, "file": r.numero,
                "aggiunte": sum(1 for c, _ in diz if c == "aggiunta"), "il": datetime.now(timezone.utc).isoformat()}
    with transaction.atomic():
        if nuovo is None:
            d = DocumentoRicevuto.objects.create(
                pratica=p, messaggio=m, tipo="allegato", blob_id=originale, documento=r,
                nome_file=f"documento-{r.numero}.{est if est != 'bin' else 'dat'}", oscuramento=stato,
                blob_oscurato=blob_o, oscuramenti=registro)
        else:
            d = nuovo
            DocumentoRicevuto.objects.filter(id=d.id).update(oscuramento=stato, blob_oscurato=blob_o,
                                                              oscuramenti=registro)
            d.refresh_from_db()
        eventi.scrivi("documento.oscurato", attore=attore,
                      dati={"documento_id": d.id, "messaggio_id": m.id, "file": r.numero, "stato": stato,
                            "occorrenze": conta, "versione": VERSIONE, "motivo": motivo},
                      pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id)
    return d


# ---------------------------------------------------------------- revisione umana (15 § 6)

def da_rivedere(utente):
    """Coda «Pubblicazione»: proposte non ancora decise nelle campagne pubbliche della persona."""
    return (DocumentoRicevuto.objects.filter(pratica__campagna__creata_da=utente, pratica__campagna__pubblica=True,
                                             revisionato_il__isnull=True, pubblico=False)
            .exclude(oscuramento__in=["fatto", "non_serve"]).select_related("pratica", "pratica__ente", "documento")
            .order_by("id"))


def approva(d: DocumentoRicevuto, utente) -> DocumentoRicevuto:
    """La persona ha visto originale e copia oscurata: la copia diventa pubblica (``fatto``, ANO-R01)."""
    with transaction.atomic():
        d.refresh_from_db()
        if d.oscuramento != "proposto" or not d.blob_oscurato_id:
            raise NonPubblicabile(f"documento {d.id}: si pubblica solo una proposta riuscita (ora {d.oscuramento})")
        ora = datetime.now(timezone.utc)
        DocumentoRicevuto.objects.filter(id=d.id).update(oscuramento="fatto", pubblico=True, revisionato_da=utente,
                                                         revisionato_il=ora)
        p = d.pratica
        eventi.scrivi("documento.pubblicato", attore=f"utente:{utente.id}",
                      dati={"documento_id": d.id, "nome": d.nome_file, "sha256_oscurato": d.blob_oscurato_id},
                      pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id, pubblico=True)
        d.refresh_from_db()
    return d


def scarta(d: DocumentoRicevuto, utente, *, nota: str | None = None) -> DocumentoRicevuto:
    """Il documento non si pubblica (``non_pubblicabile``): resta privato."""
    with transaction.atomic():
        ora = datetime.now(timezone.utc)
        DocumentoRicevuto.objects.filter(id=d.id).update(oscuramento="non_pubblicabile", pubblico=False,
                                                         revisionato_da=utente, revisionato_il=ora)
        p = d.pratica
        eventi.scrivi("documento.non_pubblicabile", attore=f"utente:{utente.id}",
                      dati={"documento_id": d.id, **({"nota": nota[:500]} if nota else {})},
                      pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id)
        d.refresh_from_db()
    return d


def ripeti(d: DocumentoRicevuto, utente, aggiunte: list[str]) -> DocumentoRicevuto:
    """Nuovo oscuramento con parole aggiunte da chi rivede (nomi di terzi, 15 § 6); resta una proposta."""
    if d.pubblico:
        raise NonPubblicabile("documento già pubblico: ritiralo prima")
    diz = dizionario(d.pratica.richiedente, aggiunte=aggiunte)
    return _salva(d.messaggio, d.documento, diz, nuovo=d, attore=f"utente:{utente.id}")


def testo(d: DocumentoRicevuto, *, oscurato: bool) -> str:
    """Testo da mostrare affiancato nella revisione (originale e copia)."""
    sha = d.blob_oscurato_id if oscurato else (d.documento.testo_blob_id if d.documento_id else d.blob_id)
    if not sha:
        return ""
    dati = archivio.leggi(sha)
    if oscurato and d.nome_file.endswith(".pdf"):
        return _testo_pdf(dati)[0]
    return dati.decode("utf-8", "replace")


def pubblici(pratica):
    return DocumentoRicevuto.objects.filter(pratica=pratica, pubblico=True).order_by("id")
