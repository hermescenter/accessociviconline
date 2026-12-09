# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scambi della pratica: conversazione e documenti (08 § 8.3, 20 § 2bis; decisione D-32 di Fabio del 9/12/2026).

Un'unica lettura per la pagina della pratica e per l'API (``GET /api/v1/pratiche/{codice}/scambi``):

- ogni messaggio (in uscita e in entrata) in ordine cronologico, con mittente, destinatario, data, oggetto e corpo
  in testo semplice diviso in testo, citazione e coda (``corpo.dividi``);
- gli allegati separati dal corpo, con nome, tipo, dimensione, data, sha256 e anteprima del testo;
- i contenitori (ZIP, email allegate) come nodi con il contenuto ad albero (cartelle e file);
- per ogni file la scheda dei metadati (``metadati_documento``, oppure la classificazione del documento fatta
  dall'interpretazione se la scheda manca) e i campi dello schema di estrazione.

Le firme digitali sono rumore tecnico (D-32): un ``.p7m`` non compare, al suo posto c'è il documento interno con il
nome senza ``.p7m``; ``smime.p7s``, ``daticert.xml``, ``postacert.eml`` e la busta di trasporto non compaiono.
"""
from aco.core import archivio
from aco.pratiche.models import Estrazione, Interpretazione, MessaggioPec, TestoDocumento
from aco.risposte import corpo as corpo_mod
from aco.risposte import descrivi, documenti
from aco.risposte import estrai_testo as et

ANTEPRIMA = 3000  # caratteri del testo mostrati nell'anteprima di un file

TIPI_MESSAGGIO = {
    "richiesta": "Richiesta di accesso", "sollecito": "Sollecito", "riesame": "Richiesta di riesame",
    "istanza_potere_sostitutivo": "Istanza al titolare del potere sostitutivo", "riformulazione": "Riformulazione",
    "segnalazione_anac": "Segnalazione ad ANAC", "risposta_ente": "Messaggio dell'ente",
    "posta_ordinaria": "Email ordinaria (non PEC)", "non_riconosciuto": "Messaggio non riconosciuto",
}
STATI_CONSEGNA = {
    "in_coda": "in coda, non ancora partito", "inviato": "inviato, in attesa della ricevuta del gestore",
    "accettato": "accettato dal gestore, in attesa della consegna", "consegnato": "consegnato all'ente",
    "non_accettato": "non accettato dal gestore: non è partito", "mancata_consegna": "non consegnato all'ente",
    "preavviso_mancata_consegna": "consegna in ritardo (preavviso del gestore)", "virus": "bloccato dal gestore",
    "senza_ricevuta_24h": "nessuna ricevuta dopo 24 ore", "errore_invio": "errore di invio", "ricevuto": "ricevuto",
}
FORMATI = {"pdf": "PDF", "ocr": "Immagine o scansione", "docx": "Documento Word", "odt": "Documento OpenDocument",
           "xlsx": "Foglio di calcolo", "zip": "Archivio ZIP", "eml": "Email allegata", "corpo": "Testo dell'email",
           "html": "Testo dell'email"}
ESITI = {
    "vuoto": "il file non contiene testo",
    "ocr_non_disponibile": "è una scansione: il testo non è stato estratto (OCR non installato)",
    "non_supportato": "formato non letto: scaricalo per aprirlo", "cifrato": "protetto da password",
    "errore": "file danneggiato o non leggibile", "troppi_file": "archivio con più di 50 file: non aperto",
    "troppo_grande": "archivio troppo grande: non aperto", "profondita": "troppi archivi uno dentro l'altro: non aperto",
    "percorso_non_ammesso": "archivio con percorsi non ammessi: non aperto",
}
SODDISFA = {"richiesta": "sì, è ciò che era stato chiesto", "ripiego": "soddisfa il ripiego",
            "parziale": "in parte", "no": "no", "incerto": "non si capisce"}


def _formato(r: TestoDocumento) -> str:
    if r.metodo in FORMATI:
        return FORMATI[r.metodo]
    n = r.nome.lower()
    for est, nome in ((".csv", "Tabella CSV"), (".xml", "File XML"), ((".htm", ".html"), "Pagina HTML"),
                      (".json", "File JSON"), (".txt", "Testo")):
        if n.endswith(est):
            return nome
    if r.tipo_mime.startswith("image/"):
        return "Immagine"
    return "File" if r.metodo in ("-", "p7m") else "Testo"


def _senza_p7m(nome: str) -> str:
    while nome.lower().endswith(".p7m"):
        nome = nome[:-4]
    return nome


def _righe(m: MessaggioPec) -> list[TestoDocumento]:
    """Documenti registrati del messaggio (li estrae ora se mancano: 20 ANR-R06 evita di rifarlo)."""
    q = TestoDocumento.objects.filter(messaggio=m, versione_strumento=et.VERSIONE).select_related("blob")
    if not q.exists():
        documenti.del_messaggio(m)
    return list(q.order_by("numero"))


def _testo(r: TestoDocumento) -> str:
    return archivio.leggi(r.testo_blob_id).decode("utf-8", "replace") if r.testo_blob_id else ""


def _classificazioni(m: MessaggioPec) -> dict[int, dict]:
    """Classificazione per documento dell'interpretazione (20 ANR-R07): ripiego se manca la scheda."""
    i = Interpretazione.objects.filter(messaggio=m).order_by("-applicata", "-id").first()
    uscita = {}
    for x in (i.dati.get("documenti_ricevuti") or []) if i else []:
        try:
            uscita[int(str(x["documento"])[1:])] = x
        except (KeyError, ValueError):
            continue
    return uscita


def _voci(m: MessaggioPec) -> list[str]:
    if m.pratica_id is None:
        return []
    from aco.campagne import categorie

    return categorie.lista((m.pratica.variabili or {}).get("documenti"))


def scheda(r: TestoDocumento, classif: dict | None, voci: list[str], estrazioni: list[Estrazione]) -> dict | None:
    """Scheda dei metadati di un file: ultima riga (una correzione umana supera la proposta), altrimenti la
    classificazione dell'interpretazione; con i campi dello schema di estrazione."""
    x = descrivi.corrente(r)
    if x is not None:
        d = dict(x.dati)
        origine = "persona" if x.autore_id else "llm"
    elif classif:
        d = {"che_cosa": classif.get("descrizione") or "", "categoria": classif.get("che_documento"),
             "cig": classif.get("cig") or [], "voci_richieste": classif.get("voci_richieste") or [],
             "soddisfa": classif.get("soddisfa"), "voce_ripiego": classif.get("voce_ripiego"),
             "citazioni": [classif["citazione"]] if classif.get("citazione") else [],
             "confidenza": classif.get("confidenza")}
        origine = "interpretazione"
    else:
        d, origine = None, None
    campi = []
    for e in estrazioni:
        for v in e.dati.get("valori") or []:
            campi.append({"campo": v.get("campo"), "valore": v.get("valore"), "riga": v.get("riga"),
                          "cig": v.get("cig"), "valido": v.get("valido"), "confidenza": v.get("confidenza"),
                          "citazione": v.get("citazione"), "stato": e.stato, "schema": e.schema.codice,
                          "estrazione_id": e.id})
    if d is None and not campi:
        return None
    d = d or {}
    return {"origine": origine, "id": x.id if x is not None else None, "stato": x.stato if x is not None else None,
            "che_cosa": d.get("che_cosa"), "categoria": d.get("categoria"), "titolo": d.get("titolo"),
            "autore": d.get("autore"), "data": d.get("data") or d.get("data_testo"), "protocollo": d.get("protocollo"),
            "cig": d.get("cig") or [],
            "voci_richieste": [{"numero": n, "voce": voci[n - 1] if 0 < n <= len(voci) else None}
                               for n in d.get("voci_richieste") or []],
            "soddisfa": d.get("soddisfa"), "soddisfa_leggibile": SODDISFA.get(d.get("soddisfa")),
            "voce_ripiego": d.get("voce_ripiego"), "sintesi": d.get("sintesi"), "citazioni": d.get("citazioni") or [],
            "confidenza": d.get("confidenza"), "errori": d.get("errori") or [], "nota": d.get("nota"),
            "campi": campi}


def _nodo_file(r: TestoDocumento, nome: str, data, ctx: dict) -> dict:
    leggibile = r.esito in ("ok", "contenitore")
    testo = _testo(r) if ctx["completo"] and r.esito == "ok" else ""
    estr = [e for e in ctx["estrazioni"] if e.dati.get("documento_sha256") == r.blob_id
            and e.dati.get("documento") == f"D{r.numero}"]
    return {"tipo_nodo": "contenitore" if r.esito == "contenitore" else "file", "n": r.numero,
            "nome": nome, "formato": _formato(r), "tipo_mime": r.tipo_mime,
            "byte": r.blob.byte if r.blob_id else None, "sha256": r.blob_id, "data": data, "pagine": r.pagine,
            "esito": r.esito, "leggibile": leggibile, "nota_esito": ESITI.get(r.esito),
            "anteprima": testo[:ANTEPRIMA], "anteprima_troncata": len(testo) > ANTEPRIMA,
            "scheda": scheda(r, ctx["classif"].get(r.numero), ctx["voci"], estr) if ctx["completo"] else None,
            "figli": []}


def _inserisci(figli: list, parti: list[str], nodo: dict) -> None:
    """Mette il nodo nell'albero delle cartelle (percorsi dentro uno ZIP)."""
    for cartella in parti[:-1]:
        esistente = next((x for x in figli if x["tipo_nodo"] == "cartella" and x["nome"] == cartella), None)
        if esistente is None:
            esistente = {"tipo_nodo": "cartella", "nome": cartella, "figli": []}
            figli.append(esistente)
        figli = esistente["figli"]
    figli.append(nodo)


def albero(righe: list[TestoDocumento], data, ctx: dict) -> list[dict]:
    """Allegati ad albero: contenitori con il loro contenuto, cartelle dagli ZIP, ``.p7m`` trasparenti (D-32)."""
    per_percorso = {r.percorso: r for r in righe}
    contenitori = sorted((r.percorso for r in righe if r.esito == "contenitore"), key=len, reverse=True)

    def padre(percorso: str) -> TestoDocumento | None:
        c = next((c for c in contenitori if percorso.startswith(c + "/")), None)
        return per_percorso[c] if c else None

    def posto(r: TestoDocumento) -> tuple[str | None, str]:
        """(percorso del contenitore visibile o None per il primo livello, percorso relativo dentro di esso)."""
        c = padre(r.percorso)
        if c is None:
            return None, r.percorso
        rel = r.percorso[len(c.percorso) + 1:]
        if c.metodo == "p7m":  # il .p7m non compare: il documento interno prende il suo posto e la sua cartella
            pc, crel = posto(c)
            cartella = crel.rsplit("/", 1)[0] if "/" in crel else ""
            base = rel.rsplit("/", 1)[-1]
            return pc, f"{cartella}/{base}" if cartella else base
        return c.percorso, rel

    radice: list[dict] = []
    nodi: dict[str, dict] = {}
    for r in righe:  # in ordine di lettura: il contenitore viene prima del suo contenuto
        if r.percorso == "corpo" or (r.metodo == "p7m" and r.esito == "contenitore"):
            continue
        pc, rel = posto(r)
        parti = [x for x in rel.split("/") if x]
        nome = parti[-1] if parti else r.nome
        if r.metodo == "p7m" or nome.lower().endswith(".p7m"):
            nome = _senza_p7m(nome) or nome  # anche un .p7m non apribile si mostra col nome del documento
        if nome == "corpo" and r.metodo in ("corpo", "html"):
            nome = "Testo dell'email"
        nodo = _nodo_file(r, nome, data, ctx)
        visibile = "/".join([*parti[:-1], nome])
        nodo["percorso"] = f"{nodi[pc]['percorso']}/{visibile}" if pc in nodi else visibile  # senza .p7m
        nodi[r.percorso] = nodo
        _inserisci(nodi[pc]["figli"] if pc in nodi else radice, parti or [nome], nodo)
    return radice


def conta_file(nodi: list[dict]) -> int:
    return sum((1 if x["tipo_nodo"] == "file" else 0) + conta_file(x["figli"]) for x in nodi)


def scambio(m: MessaggioPec, *, completo: bool = True) -> dict:
    """Un messaggio della conversazione. ``completo=False``: solo intestazione, corpo e nomi degli allegati
    (per chi vede la pratica ma non è il titolare: gli allegati in uscita contengono firma e documento d'identità)."""
    data = m.inviato_il or m.ricevuto_il
    righe = _righe(m) if (m.postacert_blob_id or m.eml_blob_id) else []
    corpo_r = next((r for r in righe if r.percorso == "corpo"), None)
    from aco.risposte.estrai import correnti

    ctx = {"completo": completo, "classif": _classificazioni(m) if m.direzione == "entrata" else {},
           "voci": _voci(m), "estrazioni": correnti(Estrazione.objects.filter(messaggio=m))}
    allegati = albero([r for r in righe if r.percorso != "corpo"], data, ctx)
    consegna = m.ricevute.filter(tipo="avvenuta-consegna").order_by("data_certificata").first() \
        if m.direzione == "uscita" else None
    return {"id": m.id, "direzione": m.direzione, "tipo": m.tipo, "tipo_leggibile": TIPI_MESSAGGIO.get(m.tipo, m.tipo),
            "da": m.da, "a": m.a, "data": data, "oggetto": m.oggetto,
            "stato": STATI_CONSEGNA.get(m.stato_pec, m.stato_pec) if m.direzione == "uscita" else None,
            "consegnato_il": consegna.data_certificata if consegna else None,
            "corpo": corpo_mod.dividi(_testo(corpo_r)) if corpo_r else {"testo": "", "citazione": "", "coda": ""},
            "allegati": allegati, "n_file": conta_file(allegati), "completo": completo}


def conversazione(p, *, titolare: bool) -> list[dict]:
    """Messaggi della pratica in ordine cronologico (quelli ancora senza data in fondo, in ordine di creazione)."""
    def chiave(m):
        d = m.inviato_il or m.ricevuto_il
        return (d is None, d.timestamp() if d else 0, m.id)

    msg = sorted(p.messaggi.all(), key=chiave)
    return [scambio(m, completo=titolare or m.direzione == "entrata") for m in msg]


def riga_scaricabile(m: MessaggioPec, numero: int) -> TestoDocumento | None:
    r = documenti.riga(m, numero)
    if r is None or not r.blob_id or r.percorso == "corpo":
        return None
    return r


def nome_scaricamento(r: TestoDocumento) -> str:
    return r.nome.replace("\\", "/").rsplit("/", 1)[-1] or f"documento-{r.numero}"


def risposta_http(r: TestoDocumento):
    """Il file come scaricamento: sempre ``attachment`` e ``nosniff`` (un HTML o un SVG dell'ente non gira mai
    nell'origine dell'applicazione), mai in cache (contiene dati personali)."""
    from django.http import HttpResponse
    from django.utils.http import content_disposition_header

    mime = r.tipo_mime or "application/octet-stream"
    if mime.startswith(("text/html", "image/svg", "application/xhtml", "text/xml", "application/xml")):
        mime = "application/octet-stream"
    risposta = HttpResponse(archivio.leggi(r.blob_id), content_type=mime)
    risposta["Content-Disposition"] = content_disposition_header(True, nome_scaricamento(r))
    risposta["X-Content-Type-Options"] = "nosniff"
    risposta["Cache-Control"] = "private, no-store"
    risposta["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return risposta
