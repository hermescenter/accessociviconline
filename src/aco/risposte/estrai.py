# SPDX-License-Identifier: AGPL-3.0-or-later
"""Estrazione dei campi dalle risposte secondo lo schema della campagna (spec 20, ANR-R20..R28).

Per ogni documento con testo di una risposta l'LLM (pacchetto ``estrai`` attivo) propone i valori dei campi dello
schema, ciascuno con citazione letterale e confidenza; il software **valida e normalizza** (tipo, valori ammessi,
unità, regole, citazione presente nel testo, CIG della pratica) e registra una riga ``estrazione`` (proposta).
Una persona può confermare, correggere o scartare: la sua decisione è una riga nuova, la proposta resta (come 05
LLM-R42). L'evento ``estrazione.completata`` porta al consumatore solo identificatori e conteggi (07 API-R25);
i valori si leggono con l'API (``/campagne/{codice}/estrazioni``).
"""
from datetime import datetime, timezone

from django.db import transaction

from aco.core import eventi
from aco.pratiche.models import Estrazione, Interpretazione, MessaggioPec, SchemaEstrazioneVersione
from aco.risposte import documenti, motore, pacchetti
from aco.risposte import schema_estrazione as SE
from aco.risposte.oscura import oscura
from aco.risposte.testo import normalizza


CON_CONTENUTO = {"documenti", "link", "diniego_parziale", "altro"}  # tipi di risposta (05) che portano dati


def _cig_pratica(m: MessaggioPec) -> list[str]:
    var = (m.pratica.variabili or {}) if m.pratica_id else {}
    return [str(x).upper() for x in (var.get("cig") or [k.get("cig") for k in var.get("contratti") or []]) if x]


def valida_valori(schema: dict, uscita: dict, testo: str, cig: list[str]) -> tuple[list[dict], list[str]]:
    """Valori dell'LLM controllati e normalizzati; i non validi restano con ``valido: false`` e confidenza 0."""
    campi = {c["nome"]: c for c in schema["campi"]}
    testo_n = normalizza(testo)
    valori, errori = [], []
    for x in uscita.get("valori") or []:
        if not isinstance(x, dict):
            errori.append("valore: non è un oggetto")
            continue
        nome = str(x.get("campo", ""))
        c = campi.get(nome)
        e = []
        voce = {"campo": nome, "valore": None, "valore_grezzo": x.get("valore"), "riga": int(x.get("riga") or 0),
                "cig": (str(x["cig"]).upper().strip() if x.get("cig") else None),
                "citazione": str(x.get("citazione") or ""), "confidenza": 0.0, "valido": False}
        if c is None:
            e.append(f"campo non dichiarato nello schema: {nome!r}")
        else:
            try:
                voce["valore"] = SE.normalizza_valore(c, x.get("valore"))
            except ValueError as err:
                e.append(f"{nome}: {err}")
            cit = voce["citazione"]
            if c.get("citazione", "obbligatoria") == "obbligatoria" and not cit:
                e.append(f"{nome}: citazione obbligatoria assente")
            elif cit and normalizza(cit) not in testo_n:
                e.append(f"{nome}: citazione assente dal testo {cit[:60]!r}")
            if not c.get("ripetibile") and voce["riga"]:
                voce["riga"] = 0
        if voce["cig"] and cig and voce["cig"] not in cig:
            e.append(f"{nome}: CIG non della pratica {voce['cig']}")
        if not e:
            try:
                voce["confidenza"] = min(1.0, max(0.0, float(x.get("confidenza", 0))))
            except (TypeError, ValueError):
                voce["confidenza"] = 0.0
            voce["valido"] = True
            if (k := SE.mappa_consumatore(c, voce["valore"])) is not None:
                voce["consumatore"] = k
        else:
            voce["errori"] = e
            errori.extend(e)
        valori.append(voce)
    if uscita.get("pertinente", True):
        trovati = {v["campo"] for v in valori if v["valido"]}
        for c in schema["campi"]:
            if c.get("obbligatorio") and c["nome"] not in trovati:
                errori.append(f"campo obbligatorio assente: {c['nome']}")
    return valori, errori


def _che_documento(m: MessaggioPec) -> dict[int, dict]:
    i = Interpretazione.objects.filter(messaggio=m).order_by("-applicata", "-id").first()
    uscita = {}
    for x in (i.dati.get("documenti_ricevuti") or []) if i else []:
        try:
            uscita[int(str(x["documento"])[1:])] = x
        except (KeyError, ValueError):
            continue
    return uscita


def estrai_messaggio(m: MessaggioPec, *, schema: SchemaEstrazioneVersione | None = None) -> list[Estrazione]:
    """Idempotente: un documento già estratto con la stessa versione dello schema non si ripete."""
    p = m.pratica
    sv = schema or (SE.per_campagna(p.campagna) if p is not None else None)
    if sv is None or not motore.disponibile():
        return []
    ultima = Interpretazione.objects.filter(messaggio=m).order_by("-applicata", "-id").first()
    if ultima is not None and ultima.tipo not in CON_CONTENUTO:
        return []  # protocollo, chiarimenti, diniego totale...: niente da estrarre (si ripete se la persona corregge)
    pac = pacchetti.carica("estrai")
    docs = documenti.del_messaggio(m)
    classif = _che_documento(m)
    con_testo = [d for d in docs if not d.contenitore and d.testo.strip()]
    altri = [d for d in con_testo if d.percorso != "corpo"]
    cig = _cig_pratica(m)
    nomi = (p.richiedente.denominazione,) if p and p.richiedente_id else ()
    nuove = []
    for d in con_testo:
        if d.percorso == "corpo" and altri and 0 not in classif:
            continue  # il corpo conta solo se è l'unico testo o se l'interpretazione lo indica come documento
        riga = documenti.riga(m, d.n)
        if Estrazione.objects.filter(messaggio=m, documento=riga, schema=sv).exists():
            continue
        testo = oscura(d.testo, nomi)  # LLM-R24: ciò che esce è pseudonimizzato
        limite = pac.parametri.get("max_caratteri_input", 60000)
        prompt = pac.componi(schema=sv.dati, versione=sv.versione, testo=testo[:limite],
                             contratti=[{"cig": c} for c in cig],
                             documento={"id": f"D{d.n}", "nome": oscura(d.nome, nomi),
                                        "che_documento": (classif.get(d.n) or {}).get("che_documento")})
        try:
            e = motore.chiama(pac, prompt)
        except Exception:  # noqa: BLE001 — rete o modello: il documento resta da estrarre
            continue
        valori, errori = valida_valori(sv.dati, e.dati, testo[:limite], cig)
        if e.errori_schema:
            errori = [*e.errori_schema, *errori]
        validi = [v["confidenza"] for v in valori if v["valido"]]
        dati = {"schema": "aco.estrazione/1", "documento": f"D{d.n}", "documento_sha256": d.sha256,
                "documento_nome": d.nome, "che_documento": (classif.get(d.n) or {}).get("che_documento"),
                "pertinente": bool(e.dati.get("pertinente", True)), "valori": valori, "errori": errori[:50],
                "note": str(e.dati.get("note") or "")[:400], "troncato": len(testo) > limite}
        with transaction.atomic():
            x = Estrazione.objects.create(messaggio=m, documento=riga, schema=sv, chiamata=e.chiamata, dati=dati,
                                          confidenza=min(validi) if validi else None,
                                          creata_il=datetime.now(timezone.utc))
            _evento(x, "sistema")
        nuove.append(x)
    return nuove


def _evento(x: Estrazione, attore: str) -> None:
    p = x.messaggio.pratica
    d = x.dati
    eventi.scrivi("estrazione.completata", attore=attore,
                  dati={"estrazione_id": x.id, "messaggio_id": x.messaggio_id, "schema": x.schema.codice,
                        "schema_versione": x.schema.versione, "documento_sha256": d.get("documento_sha256"),
                        "stato": x.stato, "campi_validi": sum(1 for v in d.get("valori", []) if v.get("valido")),
                        "campi_non_validi": sum(1 for v in d.get("valori", []) if not v.get("valido"))},
                  pratica_id=p.id if p else None, ente_id=p.ente_id if p else None,
                  campagna_id=p.campagna_id if p else None)


def decidi(x: Estrazione, utente, azione: str, *, valori: list[dict] | None = None, nota: str | None = None) -> Estrazione:
    """Decisione umana su una proposta: ``conferma``, ``correggi`` (con ``valori``) o ``scarta``; riga nuova."""
    if azione not in ("conferma", "correggi", "scarta"):
        raise ValueError(f"azione non prevista: {azione}")
    d = dict(x.dati)
    if azione == "correggi":
        if not valori:
            raise ValueError("correggi: indica i valori")
        testo = documenti.del_messaggio(x.messaggio)
        doc = next((t for t in testo if f"D{t.n}" == d.get("documento")), None)
        # una correzione umana non ha bisogno di citazione: la persona ha letto il documento
        sch = {**x.schema.dati, "campi": [{**c, "citazione": "facoltativa"} for c in x.schema.dati["campi"]]}
        nuovi, errori = valida_valori(sch, {"valori": [{**v, "confidenza": 1.0} for v in valori]},
                                      doc.testo if doc else "", _cig_pratica(x.messaggio))
        if any(not v["valido"] for v in nuovi):
            raise ValueError("; ".join(errori))
        d["valori"] = nuovi
    elif azione == "conferma":
        d["valori"] = [{**v, "confidenza": 1.0} if v.get("valido") else v for v in d.get("valori", [])]
    d["nota"] = nota
    d["proposta_id"] = x.id
    stato = {"conferma": "confermata", "correggi": "corretta", "scarta": "scartata"}[azione]
    with transaction.atomic():
        n = Estrazione.objects.create(messaggio=x.messaggio, documento=x.documento, schema=x.schema, autore=utente,
                                      stato=stato, dati=d, confidenza=1.0 if azione != "scarta" else None,
                                      creata_il=datetime.now(timezone.utc))
        _evento(n, f"utente:{utente.id}")
    return n


def correnti(q):
    """Per ogni (messaggio, documento, schema) l'ultima riga: una decisione umana supera la proposta."""
    ultime = {}
    for x in q.select_related("schema", "messaggio", "messaggio__pratica", "messaggio__pratica__ente").order_by("id"):
        ultime[(x.messaggio_id, x.documento_id, x.schema.codice)] = x
    return [x for x in ultime.values()]


# ---------------------------------------------------------------- esportazione verso il consumatore (ANR-R40)

def riga_export(x: Estrazione) -> dict:
    p = x.messaggio.pratica
    var = p.variabili or {}
    i = Interpretazione.objects.filter(messaggio=x.messaggio).order_by("-applicata", "-id").first()
    d = x.dati
    return {"id": x.id, "formato": "aco.estrazione-export/1", "stato": x.stato, "proposta_id": d.get("proposta_id"),
            "schema": x.schema.codice, "schema_versione": x.schema.versione, "schema_sha256": x.schema.sha256,
            "campagna": p.campagna.codice if p.campagna_id else None, "pratica": p.codice,
            "ente": {"codice_ipa": p.ente.codice_ipa, "codice_fiscale": getattr(p.ente, "codice_fiscale", None),
                     "categoria_ipa": p.ente.categoria_ipa},
            "contratti": [{"cig": str(k.get("cig", "")).upper(), "anno": k.get("anno")}
                          for k in (var.get("contratti") or [{"cig": c} for c in var.get("cig") or []])],
            "messaggio_id": x.messaggio_id,
            "ricevuto_il": x.messaggio.ricevuto_il.isoformat() if x.messaggio.ricevuto_il else None,
            "tipo_risposta": i.tipo if i else None, "risposta_applicata": bool(i and i.applicata),
            "documento": {"id": d.get("documento"), "sha256": d.get("documento_sha256"), "nome": d.get("documento_nome"),
                          "che_documento": d.get("che_documento")},
            "pertinente": d.get("pertinente"), "valori": d.get("valori", []), "errori": d.get("errori", []),
            "confidenza_minima": x.confidenza, "creata_il": x.creata_il.isoformat()}


def esporta_campagna(c, *, dopo: int = 0) -> list[dict]:
    """Estrazioni correnti della campagna con id > ``dopo`` (lettura incrementale del consumatore)."""
    return [riga_export(x) for x in correnti(Estrazione.objects.filter(messaggio__pratica__campagna=c))
            if x.id > dopo]


def csv_export(righe: list[dict]) -> str:
    import csv
    import io
    import json

    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["estrazione", "stato", "schema", "schema_versione", "campagna", "pratica", "ente", "documento_sha256",
                "che_documento", "campo", "riga", "cig", "valore", "valido", "confidenza", "consumatore_campo",
                "consumatore_asse", "consumatore_valore", "citazione"])
    for r in righe:
        for v in r["valori"]:
            k = v.get("consumatore") or {}
            val = v.get("valore")
            w.writerow([r["id"], r["stato"], r["schema"], r["schema_versione"], r["campagna"], r["pratica"],
                        r["ente"]["codice_ipa"], r["documento"]["sha256"], r["documento"]["che_documento"],
                        v.get("campo"), v.get("riga"), v.get("cig"),
                        json.dumps(val, ensure_ascii=False) if isinstance(val, (list, dict)) else val,
                        v.get("valido"), v.get("confidenza"), k.get("campo"), k.get("asse"), k.get("valore"),
                        v.get("citazione")])
    return f.getvalue()
