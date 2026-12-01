# SPDX-License-Identifier: AGPL-3.0-or-later
"""Testo di un messaggio dell'ente (05 § 9, senza OCR) e normalizzazione per i confronti (LLM-R20)."""
import io
import re
import unicodedata
from email import message_from_bytes, policy
from html.parser import HTMLParser

from aco.core import archivio


class _SoloTesto(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parti = []

    def handle_data(self, data):
        self.parti.append(data)


def _da_html(html: str) -> str:
    p = _SoloTesto()
    p.feed(html)
    return " ".join(p.parti)


def _da_pdf(dati: bytes) -> str:
    try:
        from pypdf import PdfReader

        return "\n".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(dati)).pages)
    except Exception:
        return ""


def estrai(dati: bytes) -> str:
    """Corpo testuale (text/plain, altrimenti HTML ripulito) più il testo degli allegati PDF (pypdf)."""
    msg = message_from_bytes(dati, policy=policy.default)
    piani, html, pdf = [], [], []
    for parte in msg.walk():
        if parte.is_multipart():
            continue
        tipo, nome = parte.get_content_type(), (parte.get_filename() or "").lower()
        if tipo == "application/pdf" or nome.endswith(".pdf"):
            pdf.append(_da_pdf(parte.get_payload(decode=True) or b""))
        elif parte.get_content_disposition() == "attachment" or nome in ("daticert.xml", "smime.p7s"):
            continue
        elif tipo == "text/plain":
            piani.append(parte.get_content())
        elif tipo == "text/html":
            html.append(_da_html(parte.get_content()))
    corpo = "\n".join(piani) if piani else "\n".join(html)
    return "\n\n".join(x.strip() for x in [corpo, *pdf] if x and x.strip())


def del_messaggio(m) -> str:
    """Il messaggio originale dell'ente (postacert.eml) se c'è, altrimenti la busta."""
    sha = m.postacert_blob_id or m.eml_blob_id
    return estrai(archivio.leggi(sha)) if sha else ""


_APICI = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "«": '"', "»": '"'})


def normalizza(t: str) -> str:
    """NFKC, parole spezzate a fine riga, apici uniformi, spazi compressi, minuscole (05 LLM-R20)."""
    t = unicodedata.normalize("NFKC", t or "").translate(_APICI)
    t = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", t)
    return re.sub(r"\s+", " ", t).strip().lower()
