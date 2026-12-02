# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ambito soggettivo dell'accesso civico per ente (spec 18): import dal file aperto dell'osservatorio.

Il file (formato ``spesaict.ambito-soggettivo-dati/1``, JSON con schema) lo pubblica analisi-spesa-ict, generato
dalle sue regole verificate su fonte primaria. Un'istantanea è inclusa nel pacchetto (``dati/ambito-soggettivo.json``)
per l'uso senza rete; ``aco ambito aggiorna`` scarica la versione corrente (AMB-R03).
Codice di colla: httpx scarica, json legge; la logica è solo la validazione minima e la sostituzione dei record.
"""
import hashlib
import json
import os
import re
from pathlib import Path

from django.db import transaction

from .indicepa import ErroreImport, scarica
from .models import AmbitoSoggettivo, ImportFonte

FORMATO = "spesaict.ambito-soggettivo-dati/1"
URL_PREDEFINITO = "https://analisi-spesa-ict.mxmap.it/dati/ambito-soggettivo/ambito.json"
ISTANTANEA = Path(__file__).parent / "dati" / "ambito-soggettivo.json"
FONTE = "ambito_soggettivo"
OBBLIGATORI = ("cf", "denominazione", "tipo", "categoria_art2bis", "esito", "livello", "url_analisi")


def cf11(v) -> str:
    """Codice fiscale normalizzato: solo cifre e lettere maiuscole; numerico a 11 cifre con gli zeri iniziali."""
    v = re.sub(r"[^0-9A-Z]", "", str(v or "").upper())
    return v.zfill(11) if v.isdigit() else v


def leggi(contenuto: bytes) -> dict:
    """Valida il file (AMB-R02): formato, versione, sha256 delle regole e campi obbligatori di ogni ente."""
    try:
        d = json.loads(contenuto.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ErroreImport(f"ambito: JSON non valido ({e})") from e
    if not isinstance(d, dict) or d.get("formato") != FORMATO:
        raise ErroreImport(f"ambito: formato atteso {FORMATO}, trovato {d.get('formato') if isinstance(d, dict) else None!r}")
    if not d.get("versione") or not re.fullmatch(r"[0-9a-f]{64}", str((d.get("fonte") or {}).get("sha256", ""))):
        raise ErroreImport("ambito: mancano versione o fonte.sha256")
    visti = set()
    for i, e in enumerate(d.get("enti") or []):
        manca = [k for k in OBBLIGATORI if not e.get(k)]
        if manca:
            raise ErroreImport(f"ambito: ente {i} senza {', '.join(manca)}")
        cf = cf11(e["cf"])
        if cf in visti:
            raise ErroreImport(f"ambito: codice fiscale ripetuto {cf}")
        visti.add(cf)
        if not isinstance(e.get("titoli") or [], list):
            raise ErroreImport(f"ambito: {cf} titoli non è una lista")
    return d


def importa(sorgente: str | None = None, *, istantanea: bool = False, forza: bool = False) -> ImportFonte:
    """AMB-R03/R04: scarica (URL, file o istantanea del pacchetto), valida, archivia e sostituisce tutti i record in una
    transazione. Stesso sha256 dell'ultimo import riuscito e senza ``forza``: esito «invariato», nessuna scrittura."""
    if istantanea:
        sorgente, contenuto = str(ISTANTANEA), ISTANTANEA.read_bytes()
    else:
        sorgente = sorgente or os.environ.get("ACO_AMBITO_URL") or URL_PREDEFINITO
        contenuto = scarica(sorgente)
    sha = hashlib.sha256(contenuto).hexdigest()
    ultimo = ImportFonte.objects.filter(fonte=FONTE, esito="ok").order_by("-id").first()
    if ultimo and ultimo.sha256 == sha and not forza:
        return ImportFonte.objects.create(fonte=FONTE, url=sorgente, sha256=sha, righe=0, esito="invariato",
                                          nota="stesso sha256 dell'ultimo import")
    d = leggi(contenuto)
    from aco.core import archivio

    archivio.salva(contenuto, tipo_mime="application/json", nome_origine="ambito-soggettivo.json")
    with transaction.atomic():
        imp = ImportFonte.objects.create(fonte=FONTE, url=sorgente, sha256=sha, esito="in_corso",
                                         nota=f"versione {d['versione']} del {d.get('data', '?')}, regole sha256 {d['fonte']['sha256']}")
        AmbitoSoggettivo.objects.all().delete()
        AmbitoSoggettivo.objects.bulk_create([AmbitoSoggettivo(
            codice_fiscale=cf11(e["cf"]), slug=e.get("slug") or "", denominazione=e["denominazione"], tipo=e["tipo"],
            categoria_art2bis=e["categoria_art2bis"], esito=e["esito"], livello=e["livello"],
            motivazione=e.get("motivazione") or "", controllo=e.get("controllo") or "", catena=e.get("catena") or [],
            termine=e.get("termine") or "", titoli=e.get("titoli") or [], prove=e.get("prove") or [],
            categoria_richiesta=e.get("categoria_richiesta") or "", conclusione_richiesta=e.get("conclusione_richiesta") or "",
            url_analisi=e["url_analisi"], fonte_versione=str(d["versione"]), fonte_sha256=d["fonte"]["sha256"],
            import_fonte=imp) for e in d.get("enti") or []])
        imp.righe = len(d.get("enti") or [])
        imp.esito = "ok"
        imp.save(update_fields=["righe", "esito"])
    return imp


def per_ente(codice_fiscale) -> AmbitoSoggettivo | None:
    cf = cf11(codice_fiscale)
    return AmbitoSoggettivo.objects.filter(codice_fiscale=cf).first() if cf else None


def _data(x) -> str:
    """AAAA-MM-GG -> GG/MM/AAAA; AAAA-MM -> MM/AAAA; il resto com'è."""
    s = str(x or "")
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(.*)", s)
    if m:
        return f"{int(m[3])}/{int(m[2])}/{m[1]}{m[4]}"
    m = re.fullmatch(r"(\d{4})-(\d{2})", s)
    return f"{int(m[2])}/{m[1]}" if m else s


def variabili_richiesta(a: AmbitoSoggettivo | None) -> dict | None:
    """AMB-R10: variabili del blocco «Ambito di applicazione» del modello di richiesta (v4), solo se l'ente ha titoli
    e una conclusione per la richiesta; altrimenti None (nessun blocco)."""
    if a is None or not a.titoli or not a.conclusione_richiesta:
        return None
    righe = []
    for t in a.titoli:
        f = t.get("fonte") or {}
        righe.append({"isin": t.get("isin") or "ISIN non indicato", "data_emissione": _data(t.get("emissione")),
                      "mercato": t.get("mercato_descrizione") or t.get("mercato") or "mercato non indicato",
                      "scadenza": _data(t.get("scadenza")) or "non indicata",
                      "data_rimborso": _data(t.get("rimborso")) if t.get("rimborso") else
                      ("in circolazione" if t.get("in_circolazione") else "non indicato"),
                      "fonte": f.get("url") or f.get("nota") or "analisi"})
    return {"ambito_categoria": a.categoria_richiesta or a.categoria_art2bis,
            "ambito_controllo": a.controllo or "", "ambito_titoli": righe, "ambito_analisi_url": a.url_analisi,
            "ambito_conclusione": a.conclusione_richiesta, "ambito_fonte": f"{a.fonte_versione} sha256 {a.fonte_sha256}"}


def documento(a: AmbitoSoggettivo) -> dict:
    """Lettura API (AMB-R06): il record com'è stato importato, con versione e sha256 della fonte."""
    return {"codice_fiscale": a.codice_fiscale, "slug": a.slug, "denominazione": a.denominazione, "tipo": a.tipo,
            "categoria_art2bis": a.categoria_art2bis, "esito": a.esito, "livello": a.livello, "motivazione": a.motivazione,
            "controllo": a.controllo, "catena": a.catena, "termine": a.termine, "titoli": a.titoli, "prove": a.prove,
            "categoria_richiesta": a.categoria_richiesta, "conclusione_richiesta": a.conclusione_richiesta,
            "url_analisi": a.url_analisi,
            "fonte": {"versione": a.fonte_versione, "sha256": a.fonte_sha256, "url": a.import_fonte.url,
                      "sha256_file": a.import_fonte.sha256, "importato_il": a.import_fonte.scaricato_il.isoformat()}}
