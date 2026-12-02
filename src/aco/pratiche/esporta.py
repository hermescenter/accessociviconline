# SPDX-License-Identifier: AGPL-3.0-or-later
"""ZIP della pratica come prova (10 DLP-R01): zipfile della libreria standard, nessun formato nostro.

Contenuto: ``richiesta.pdf``, ogni ``.eml`` inviato e ricevuto byte per byte, le ricevute PEC con
``daticert.xml``, i documenti ricevuti, ``eventi.jsonl`` e ``manifest.json`` con lo sha256 di ogni file.
Contiene dati personali: si consegna solo al titolare, mai in cache (DLP-R02).
"""
import hashlib
import io
import json
import re
import zipfile

from django.db.models import Q

from aco.core import archivio, eventi
from aco.core.models import Evento
from aco.pratiche.models import RicevutaPec

DATA_FISSA = (1980, 1, 1, 0, 0, 0)  # stesso contenuto, stesso ZIP


def _nome(s: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", s or "file").strip("._") or "file"


def file_della_pratica(p) -> list[tuple[str, bytes]]:
    out: list[tuple[str, bytes]] = []
    if p.pdf_blob_id:
        out.append(("richiesta.pdf", archivio.leggi(p.pdf_blob_id)))
    for m in p.messaggi.order_by("id"):
        if m.eml_blob_id:
            out.append((f"messaggi/{m.id:06d}-{m.direzione}-{_nome(m.tipo)}.eml", archivio.leggi(m.eml_blob_id)))
    for r in RicevutaPec.objects.filter(messaggio__pratica=p).order_by("id"):
        base = f"ricevute/{r.id:06d}-{_nome(r.tipo)}"
        out.append((f"{base}.eml", archivio.leggi(r.eml_blob_id)))
        out.append((f"{base}-daticert.xml", archivio.leggi(r.daticert_blob_id)))
    for d in p.documenti.filter(tipo="allegato").order_by("id"):
        out.append((f"documenti/{d.id:06d}-{_nome(d.nome_file)}", archivio.leggi(d.blob_id)))
    # Anche gli eventi PEC senza pratica ma legati a un suo messaggio (es. pec.anomalia, invio.rinviato)
    mid = list(p.messaggi.values_list("id", flat=True))
    q = Q(pratica_id=p.id) | Q(pratica_id__isnull=True, dati__messaggio_id__in=mid) if mid else Q(pratica_id=p.id)
    righe = [json.dumps({**eventi.campi(e), "hash_prec": e.hash_prec, "hash": e.hash}, ensure_ascii=False,
                        sort_keys=True) for e in Evento.objects.filter(q).order_by("id")]
    link = [{"id": d.id, "url": d.url} for d in p.documenti.filter(tipo="link").order_by("id")]
    out.append(("eventi.jsonl", ("\n".join(righe) + "\n").encode("utf-8")))
    if link:
        out.append(("documenti/link.json", json.dumps(link, ensure_ascii=False, indent=2).encode("utf-8")))
    return out


def zip_pratica(p, *, attore: str) -> bytes:
    file = file_della_pratica(p)
    manifest = {"pratica": p.codice, "stato": p.stato, "esito": p.esito,
                "file": [{"nome": n, "byte": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in file]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, contenuto in [*file, ("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2)
                                        .encode("utf-8"))]:
            zi = zipfile.ZipInfo(f"{p.codice}/{nome}", DATA_FISSA)
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, contenuto)
    dati = buf.getvalue()
    eventi.scrivi("pratica.esportata", attore=attore,
                  dati={"file": len(file), "sha256": hashlib.sha256(dati).hexdigest()},
                  pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id)
    return dati
