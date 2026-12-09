# SPDX-License-Identifier: AGPL-3.0-or-later
"""Estrazione completa del testo di una risposta dell'ente (05 § 9, LLM-R80..R84; 20 ANR-R01..R06).

Per ogni messaggio si ottiene l'elenco dei **documenti**: il corpo e ogni allegato, anche dentro contenitori
(``.p7m``, ``.zip``, ``.eml`` annidati), ciascuno con sha256, metodo ed esito. I contenitori contano come livelli:
al massimo 3 in tutto (un p7m dentro uno zip dentro un eml è al terzo livello). Nessun file si scrive fuori
dall'archivio: zip e p7m si aprono in memoria, con contatori sui byte letti.

Strumenti (riuso, nessuna dipendenza nuova obbligatoria):

- PDF: ``pypdf``; se la media è sotto 100 caratteri per pagina il PDF è «scansionato» e passa all'OCR;
- OCR (facoltativo): ``ocrmypdf`` se installato (extra ``[ocr]``), altrimenti ``pytesseract`` o il comando
  ``tesseract`` sulle immagini delle pagine; senza OCR il documento ha esito ``ocr_non_disponibile``;
- ``.p7m`` (CAdES): ``asn1crypto`` (DER, BER, base64 o PEM), anche annidati; si **sbusta in silenzio**: la firma
  non si verifica e non si mostra (decisione D-32 del 9/12/2026), il documento interno prende il nome senza ``.p7m``;
- DOCX, ODT, XLSX: ``zipfile`` e ``xml.etree`` della libreria standard (testo, paragrafi e righe di tabella);
- rumore tecnico escluso ovunque, anche dentro ZIP ed email allegate: ``daticert.xml``, ``smime.p7s``, firme
  staccate ``.p7s``, marche temporali ``.tsr``, parti ``application/pkcs7-signature`` (``RUMORE``).
"""
from __future__ import annotations

import base64
import io
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

VERSIONE = "estrai-testo-v2"  # v2 (9/12/2026): rumore tecnico escluso anche nei contenitori, HTML ripulito
MAX_LIVELLI = 3            # 05 § 9: ricorsione complessiva
MAX_FILE_ZIP = 50          # oltre, l'archivio intero è rifiutato
MAX_BYTE_ZIP = 200 * 1024 * 1024  # decompressi, misurati a flusso
MIN_CARATTERI_PAGINA = 100  # sotto questa media il PDF è considerato scansionato
MAX_RIGHE_FOGLIO = 500
ESCLUSI = {"daticert.xml", "certdata.xml", "smime.p7s"}
ESTENSIONI_RUMORE = (".p7s", ".tsr")
MIME_RUMORE = {"application/pkcs7-signature", "application/x-pkcs7-signature", "application/timestamp-reply"}
IMMAGINI = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif")
TESTO = (".txt", ".csv", ".xml", ".json", ".htm", ".html")
# esiti che lasciano il documento senza testo utile: la risposta va in revisione (ANR-R04)
ILLEGGIBILI = {"ocr_non_disponibile", "non_supportato", "cifrato", "errore", "troppi_file", "troppo_grande",
               "profondita", "percorso_non_ammesso", "vuoto"}


@dataclass
class Documento:
    n: int
    percorso: str          # «corpo», «allegati.zip/contratto.pdf.p7m/contratto.pdf»
    nome: str
    livello: int           # 0 corpo, 1 allegato del messaggio, 2 dentro un contenitore, ...
    tipo_mime: str
    metodo: str            # corpo, html, pdf, ocr, p7m, zip, eml, docx, odt, xlsx, testo, immagine, -
    esito: str             # ok, contenitore, ocr_non_disponibile, non_supportato, cifrato, ...
    sha256: str
    testo: str = ""
    pagine: int | None = None
    dati: bytes = field(default=b"", repr=False)

    @property
    def contenitore(self) -> bool:
        return self.esito == "contenitore"

    @property
    def leggibile(self) -> bool:
        return self.esito in ("ok", "contenitore")


# ---------------------------------------------------------------- formati

def rumore(nome: str, mime: str = "") -> bool:
    """File tecnici della PEC e delle firme digitali: non sono documenti, non si mostrano (D-32)."""
    n = (nome or "").lower().rsplit("/", 1)[-1]
    return n in ESCLUSI or n.endswith(ESTENSIONI_RUMORE) or (mime or "").lower() in MIME_RUMORE


_BLOCCHI = {"br", "p", "div", "tr", "li", "table", "h1", "h2", "h3", "h4", "h5", "h6", "hr"}
_SALTA = {"script", "style", "head", "title", "template", "noscript"}


class _SoloTesto(HTMLParser):
    """Solo il testo, mai il markup: script e stili scartati; ``blockquote`` segnato per le citazioni."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parti = []
        self.salta = 0

    def handle_data(self, data):
        if not self.salta:
            self.parti.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in _SALTA:
            self.salta += 1
        elif tag == "blockquote":
            self.parti.append("\n\x01")
        elif tag in _BLOCCHI:
            self.parti.append("\n")

    def handle_endtag(self, tag):
        if tag in _SALTA:
            self.salta = max(0, self.salta - 1)
        elif tag == "blockquote":
            self.parti.append("\x02\n")
        elif tag in _BLOCCHI:
            self.parti.append("\n")


def da_html(html: str) -> str:
    """Testo semplice da HTML: niente markup né script; i ``blockquote`` diventano righe che iniziano con «> »."""
    p = _SoloTesto()
    p.feed(html)
    p.close()
    righe, livello = [], 0
    for riga in "".join(p.parti).replace("\xa0", " ").split("\n"):
        prima = livello
        livello = max(0, livello + riga.count("\x01") - riga.count("\x02"))
        riga = re.sub(r"[ \t]+", " ", riga.replace("\x01", "").replace("\x02", "")).strip()
        quanti = max(prima, livello)
        righe.append(("> " * quanti + riga) if quanti and riga else riga)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(righe)).strip()


def _decodifica(dati: bytes) -> str:
    for cod in ("utf-8", "cp1252", "latin-1"):
        try:
            return dati.decode(cod)
        except UnicodeDecodeError:
            continue
    return dati.decode("utf-8", "replace")


def sbusta_p7m(dati: bytes) -> bytes | None:
    """Contenuto firmato di un CAdES (DER/BER, poi base64 o PEM); None se non è un p7m con contenuto."""
    from asn1crypto import cms

    candidati = [dati]
    testo = dati.strip()
    if testo[:1] not in (b"\x30",):
        corpo = re.sub(rb"-----(BEGIN|END)[^-]*-----", b"", testo)
        try:
            candidati.append(base64.b64decode(re.sub(rb"\s+", b"", corpo), validate=False))
        except ValueError:
            pass
    for c in candidati:
        try:
            ci = cms.ContentInfo.load(c)
            if ci["content_type"].native != "signed_data":
                continue
            v = ci["content"]["encap_content_info"]["content"].native
            if v:
                return v
        except Exception:  # noqa: BLE001 — qualunque struttura non valida: non è un p7m leggibile
            continue
    return None


def _xml_testi(radice, tag_par: set[str], tag_riga: set[str], tag_cella: set[str], tag_testo: set[str]) -> str:
    """Paragrafi una riga ciascuno; righe di tabella con le celle separate da « | »."""
    righe: list[str] = []

    def testo_di(el) -> str:
        parti = []
        for x in el.iter():
            loc = x.tag.rsplit("}", 1)[-1]
            if loc in tag_testo and x.text:
                parti.append(x.text)
            elif loc in ("tab", "s"):
                parti.append(" ")
        return "".join(parti).strip()

    def visita(el):
        for figlio in el:
            loc = figlio.tag.rsplit("}", 1)[-1]
            if loc in tag_riga:
                celle = [testo_di(c) for c in figlio if c.tag.rsplit("}", 1)[-1] in tag_cella]
                if any(celle):
                    righe.append(" | ".join(celle))
            elif loc in tag_par:
                t = testo_di(figlio)
                if t:
                    righe.append(t)
            else:
                visita(figlio)

    visita(radice)
    return "\n".join(righe)


def da_docx(z: zipfile.ZipFile) -> str:
    return _xml_testi(ET.fromstring(z.read("word/document.xml")), {"p"}, {"tr"}, {"tc"}, {"t"})


def da_odt(z: zipfile.ZipFile) -> str:
    # in ODT il testo sta nel contenuto degli elementi text:p/text:h e dei loro span
    radice = ET.fromstring(z.read("content.xml"))
    for el in radice.iter():
        if el.tail and el.tag.rsplit("}", 1)[-1] in ("span", "s", "tab", "a"):
            el.text = (el.text or "") + el.tail
            el.tail = None
    return _xml_testi(radice, {"p", "h"}, {"table-row"}, {"table-cell"}, {"p", "h", "span", "a"})


def da_xlsx(z: zipfile.ZipFile) -> str:
    """Celle dei fogli, una riga per riga del foglio (al massimo 500 righe per foglio)."""
    condivise = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")):
            condivise.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))
    uscita = []
    for nome in sorted(n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)):
        uscita.append(f"[foglio {nome.rsplit('/', 1)[-1][:-4]}]")
        for i, riga in enumerate(r for r in ET.fromstring(z.read(nome)).iter() if r.tag.endswith("}row")):
            if i >= MAX_RIGHE_FOGLIO:
                uscita.append("[…righe omesse]")
                break
            celle = []
            for c in riga:
                if not c.tag.endswith("}c"):
                    continue
                v = next((x.text for x in c.iter() if x.tag.endswith("}v") or x.tag.endswith("}t")), None) or ""
                if c.get("t") == "s" and v.isdigit() and int(v) < len(condivise):
                    v = condivise[int(v)]
                celle.append(v)
            if any(celle):
                uscita.append(" | ".join(celle))
    return "\n".join(uscita)


# ---------------------------------------------------------------- OCR (facoltativo)

def _cartella_lavoro() -> Path:
    """Cartella di lavoro dentro la cartella dati dell'istanza (mai /tmp condiviso, LLM-R15)."""
    try:
        from django.conf import settings

        base = Path(settings.DATI) / "lavoro" / "ocr"
    except Exception:  # noqa: BLE001 — fuori da Django (strumenti): cartella locale
        base = Path(".lavoro") / "ocr"
    base.mkdir(parents=True, exist_ok=True)
    return base


def ocr_immagine(dati: bytes) -> str | None:
    """Testo di un'immagine con Tesseract (lingua ita); None se l'OCR non è disponibile."""
    try:
        import pytesseract
        from PIL import Image

        return pytesseract.image_to_string(Image.open(io.BytesIO(dati)), lang="ita")
    except ImportError:
        pass
    except Exception:  # noqa: BLE001 — immagine non leggibile o lingua mancante: si prova il comando
        pass
    exe = shutil.which("tesseract")
    if not exe:
        return None
    with tempfile.TemporaryDirectory(dir=_cartella_lavoro()) as d:
        f = Path(d) / "pagina"
        f.write_bytes(dati)
        for lingua in (["-l", "ita"], []):
            r = subprocess.run([exe, str(f), "stdout", *lingua], capture_output=True, timeout=600, check=False)
            if r.returncode == 0:
                return _decodifica(r.stdout)
    return None


def ocr_pdf(dati: bytes) -> str | None:
    """OCR di un PDF scansionato: OCRmyPDF se c'è (testo «sidecar»), altrimenti le immagini delle pagine."""
    try:
        import ocrmypdf

        with tempfile.TemporaryDirectory(dir=_cartella_lavoro()) as d:
            ingresso, uscita, testo = Path(d) / "in.pdf", Path(d) / "out.pdf", Path(d) / "testo.txt"
            ingresso.write_bytes(dati)
            ocrmypdf.ocr(ingresso, uscita, language="ita", sidecar=testo, skip_text=True, progress_bar=False)
            return testo.read_text(encoding="utf-8", errors="replace")
    except ImportError:
        pass
    except Exception:  # noqa: BLE001 — OCRmyPDF presente ma fallito: si prova con le immagini
        pass
    try:
        from pypdf import PdfReader

        pagine = []
        for pg in PdfReader(io.BytesIO(dati)).pages:
            for img in pg.images:
                t = ocr_immagine(img.data)
                if t is None:
                    return None
                pagine.append(t)
        return "\n".join(pagine)
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------- visita

def _tipo(nome: str, dati: bytes, mime: str) -> str:
    n = nome.lower()
    if n.endswith(".p7m") or mime in ("application/pkcs7-mime", "application/x-pkcs7-mime"):
        return "p7m"
    if n.endswith(".eml") or mime == "message/rfc822":
        return "eml"
    if dati[:4] == b"%PDF" or n.endswith(".pdf"):
        return "pdf"
    if dati[:4] == b"PK\x03\x04":
        try:
            nomi = set(zipfile.ZipFile(io.BytesIO(dati)).namelist())
        except zipfile.BadZipFile:
            return "non_supportato"
        if "word/document.xml" in nomi:
            return "docx"
        if "content.xml" in nomi and "mimetype" in nomi:
            return "odt"
        if "xl/workbook.xml" in nomi:
            return "xlsx"
        return "zip"
    if n.endswith(IMMAGINI) or dati[:8] == b"\x89PNG\r\n\x1a\n" or dati[:3] == b"\xff\xd8\xff" \
            or dati[:4] in (b"II*\x00", b"MM\x00*"):
        return "immagine"
    if n.endswith(TESTO) or mime.startswith("text/"):
        return "testo"
    if dati[:1] == b"\x30" and len(dati) > 64:  # forse un DER senza estensione
        return "p7m"
    return "non_supportato"


class _Visita:
    def __init__(self):
        self.documenti: list[Documento] = []

    def aggiungi(self, **kw) -> Documento:
        d = Documento(n=len(self.documenti), sha256=sha256(kw.get("dati", b"")).hexdigest(), **kw)
        self.documenti.append(d)
        return d

    def file(self, nome: str, dati: bytes, livello: int, padre: str, mime: str = "") -> None:
        if rumore(nome, mime):
            return
        percorso = f"{padre}/{nome}" if padre else nome
        base = {"percorso": percorso, "nome": nome, "livello": livello, "dati": dati,
                "tipo_mime": mime or "application/octet-stream"}
        if livello > MAX_LIVELLI:
            self.aggiungi(metodo="-", esito="profondita", **base)
            return
        tipo = _tipo(nome, dati, mime)
        if tipo == "p7m":
            interno = sbusta_p7m(dati)
            if interno is None:
                self.aggiungi(metodo="p7m", esito="non_supportato", **base)
                return
            self.aggiungi(metodo="p7m", esito="contenitore", **{**base, "tipo_mime": "application/pkcs7-mime"})
            nome_int = nome[:-4] if nome.lower().endswith(".p7m") else nome + ".contenuto"
            self.file(nome_int, interno, livello + 1, percorso)
        elif tipo == "eml":
            self.aggiungi(metodo="eml", esito="contenitore", **{**base, "tipo_mime": "message/rfc822"})
            self.messaggio(dati, livello + 1, percorso)
        elif tipo == "zip":
            self.zip(dati, livello, base)
        elif tipo == "pdf":
            self.pdf(dati, base)
        elif tipo in ("docx", "odt", "xlsx"):
            try:
                z = zipfile.ZipFile(io.BytesIO(dati))
                testo = {"docx": da_docx, "odt": da_odt, "xlsx": da_xlsx}[tipo](z)
                self.aggiungi(metodo=tipo, esito="ok" if testo.strip() else "vuoto", testo=testo, **base)
            except Exception:  # noqa: BLE001
                self.aggiungi(metodo=tipo, esito="errore", **base)
        elif tipo == "immagine":
            t = ocr_immagine(dati)
            self.aggiungi(metodo="ocr", esito="ocr_non_disponibile" if t is None else ("ok" if t.strip() else "vuoto"),
                          testo=t or "", pagine=1, **base)
        elif tipo == "testo":
            t = _decodifica(dati)
            if nome.lower().endswith((".htm", ".html")) or mime == "text/html":
                t = da_html(t)
            self.aggiungi(metodo="testo", esito="ok" if t.strip() else "vuoto", testo=t, **base)
        else:
            self.aggiungi(metodo="-", esito="non_supportato", **base)

    def pdf(self, dati: bytes, base: dict) -> None:
        from pypdf import PdfReader

        try:
            r = PdfReader(io.BytesIO(dati))
            if r.is_encrypted and not r.decrypt(""):
                self.aggiungi(metodo="pdf", esito="cifrato", **base)
                return
            pagine = [pg.extract_text() or "" for pg in r.pages]
        except Exception:  # noqa: BLE001
            self.aggiungi(metodo="pdf", esito="errore", **base)
            return
        testo = "\n".join(pagine)
        n = max(len(pagine), 1)
        if len(testo.strip()) / n >= MIN_CARATTERI_PAGINA:
            self.aggiungi(metodo="pdf", esito="ok", testo=testo, pagine=len(pagine), **base)
            return
        t = ocr_pdf(dati)  # scansionato (05 § 9)
        if t is None:
            self.aggiungi(metodo="pdf", esito="ocr_non_disponibile", testo=testo, pagine=len(pagine), **base)
        else:
            self.aggiungi(metodo="ocr", esito="ok" if t.strip() else "vuoto", testo=t, pagine=len(pagine), **base)

    def zip(self, dati: bytes, livello: int, base: dict) -> None:
        try:
            z = zipfile.ZipFile(io.BytesIO(dati))
            voci = [i for i in z.infolist() if not i.is_dir()]
        except zipfile.BadZipFile:
            self.aggiungi(metodo="zip", esito="errore", **base)
            return
        if len(voci) > MAX_FILE_ZIP:
            self.aggiungi(metodo="zip", esito="troppi_file", **base)
            return
        for i in voci:
            p = i.filename.replace("\\", "/")
            if p.startswith("/") or re.match(r"^[a-zA-Z]:", p) or ".." in p.split("/"):
                self.aggiungi(metodo="zip", esito="percorso_non_ammesso", **base)
                return
        contenuti, letti = [], 0
        for i in voci:
            if i.flag_bits & 0x1:
                contenuti.append((i.filename, None))
                continue
            parti = []
            with z.open(i) as f:  # contatore sui byte letti, non sul file_size dichiarato
                while blocco := f.read(1 << 20):
                    letti += len(blocco)
                    if letti > MAX_BYTE_ZIP:
                        self.aggiungi(metodo="zip", esito="troppo_grande", **base)
                        return
                    parti.append(blocco)
            contenuti.append((i.filename, b"".join(parti)))
        self.aggiungi(metodo="zip", esito="contenitore", **{**base, "tipo_mime": "application/zip"})
        for nome, cont in contenuti:
            if cont is None:
                self.aggiungi(metodo="zip", esito="cifrato", percorso=f"{base['percorso']}/{nome}", nome=nome,
                              livello=livello + 1, tipo_mime="application/octet-stream")
            else:
                self.file(nome.replace("\\", "/"), cont, livello + 1, base["percorso"])

    def messaggio(self, dati: bytes, livello: int, padre: str) -> None:
        msg = message_from_bytes(dati, policy=policy.default)
        piani, html, allegati = [], [], []

        def parti(m):
            if m.is_multipart() and m.get_content_type() != "message/rfc822":
                for x in m.iter_parts():
                    yield from parti(x)
            else:
                yield m

        for parte in parti(msg):
            tipo, nome = parte.get_content_type(), parte.get_filename() or ""
            if rumore(nome, tipo):
                continue
            if tipo == "message/rfc822":
                interno = parte.get_payload()
                corpo = interno[0].as_bytes() if isinstance(interno, list) and interno else b""
                allegati.append((nome or "messaggio.eml", corpo, tipo))
            elif nome or parte.get_content_disposition() == "attachment":
                allegati.append((nome or f"allegato-{len(allegati) + 1}", parte.get_payload(decode=True) or b"", tipo))
            elif tipo == "text/plain":
                piani.append(parte.get_content())
            elif tipo == "text/html":
                html.append(da_html(parte.get_content()))
        corpo = ("\n".join(piani) if piani else "\n".join(html)).strip()
        percorso = f"{padre}/corpo" if padre else "corpo"
        self.aggiungi(percorso=percorso, nome="corpo del messaggio", livello=livello if padre else 0,
                      tipo_mime="text/plain", metodo="corpo" if piani else "html", esito="ok" if corpo else "vuoto",
                      testo=corpo, dati=corpo.encode("utf-8"))
        for nome, cont, tipo in allegati:
            self.file(nome, cont, livello if padre else 1, padre, tipo)


def documenti(eml: bytes) -> list[Documento]:
    """Documenti di un messaggio (corpo per primo, poi allegati in ordine, anche annidati)."""
    v = _Visita()
    v.messaggio(eml, 0, "")
    return v.documenti


def intestazione(d: Documento) -> str:
    """Intestazione di un documento nel testo inviato all'LLM (LLM-R83)."""
    pag = f", {d.pagine} pagine" if d.pagine else ""
    return f"=== DOCUMENTO D{d.n}: {d.nome} (sha256 {d.sha256[:12]}{pag}, metodo: {d.metodo}, esito: {d.esito}) ==="


def componi(docs: list[Documento]) -> str:
    """Corpo, poi ogni documento con testo preceduto dalla sua intestazione (LLM-R83)."""
    parti = []
    for d in docs:
        if d.contenitore:
            continue
        if d.percorso == "corpo":
            parti.append(d.testo.strip())
        elif d.testo.strip():
            parti.append(f"{intestazione(d)}\n{d.testo.strip()}")
        else:
            parti.append(intestazione(d))
    return "\n\n".join(p for p in parti if p)
