# SPDX-License-Identifier: AGPL-3.0-or-later
"""Documenti di una risposta, con il testo estratto registrato (05 LLM-R82, 20 ANR-R01..R03).

Ogni documento (corpo, allegato, file dentro p7m/zip/eml) va nell'archivio content-addressed con il suo sha256;
il testo estratto pure. La tabella ``testo_documento`` li lega al messaggio con metodo, esito, pagine e versione
dello strumento: la seconda lettura riusa le righe e non rifà l'OCR; si ricalcola solo se cambia la versione.
"""
from datetime import datetime, timezone

from django.db import transaction

from aco.core import archivio
from aco.pratiche.models import MessaggioPec, TestoDocumento
from aco.risposte import estrai_testo as et


def _sorgente(m: MessaggioPec) -> bytes | None:
    sha = m.postacert_blob_id or m.eml_blob_id
    return archivio.leggi(sha) if sha else None


def del_messaggio(m: MessaggioPec) -> list[et.Documento]:
    """Documenti del messaggio, dal registro se già estratti con questa versione, altrimenti estratti ora."""
    righe = list(TestoDocumento.objects.filter(messaggio=m, versione_strumento=et.VERSIONE).order_by("numero"))
    if righe:
        return [et.Documento(n=r.numero, percorso=r.percorso, nome=r.nome, livello=r.livello, tipo_mime=r.tipo_mime,
                             metodo=r.metodo, esito=r.esito, sha256=r.blob_id or "", pagine=r.pagine,
                             testo=archivio.leggi(r.testo_blob_id).decode("utf-8") if r.testo_blob_id else "")
                for r in righe]
    dati = _sorgente(m)
    if dati is None:
        return []
    docs = et.documenti(dati)
    if m.pk is None:
        return docs
    ora = datetime.now(timezone.utc)
    with transaction.atomic():
        for d in docs:
            blob = archivio.salva(d.dati, tipo_mime=d.tipo_mime, nome_origine=d.nome[:200], privato=True,
                                  contiene_dati_personali=True)
            tb = archivio.salva(d.testo.encode("utf-8"), tipo_mime="text/plain", privato=True,
                                contiene_dati_personali=True) if d.testo else None
            TestoDocumento.objects.get_or_create(
                messaggio=m, versione_strumento=et.VERSIONE, percorso=d.percorso,
                defaults={"numero": d.n, "nome": d.nome, "livello": d.livello, "tipo_mime": d.tipo_mime, "blob": blob,
                          "testo_blob": tb, "metodo": d.metodo, "esito": d.esito, "caratteri": len(d.testo),
                          "pagine": d.pagine, "creato_il": ora})
    return docs


def riga(m: MessaggioPec, numero: int) -> TestoDocumento | None:
    return TestoDocumento.objects.filter(messaggio=m, versione_strumento=et.VERSIONE, numero=numero).first()
