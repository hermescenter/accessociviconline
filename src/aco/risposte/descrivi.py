# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scheda dei metadati di **ogni file** ricevuto (20 § 2bis, ANR-R08; decisione D-32 di Fabio del 9/12/2026).

Per ogni messaggio in entrata (risposta dell'ente, posta ordinaria, messaggio non riconosciuto, collegato o no a una
pratica) e per ogni file con testo, anche dentro ZIP, ``.p7m`` ed email allegate, l'LLM (pacchetto ``descrivi``
attivo) dice che cos'è in parole semplici, titolo, autore, data, protocollo, CIG, voci della richiesta, se soddisfa la
richiesta o il ripiego, sintesi, citazioni e confidenza. Il software controlla citazioni, CIG e voci (come 20 ANR-R07)
e registra una riga ``metadati_documento`` (proposta). Una persona corregge con una riga nuova (la proposta resta).

Il job ``risposte_descrivi`` registra subito i documenti di ogni messaggio in entrata (anche senza LLM, così la pagina
della pratica li mostra) e, con l'LLM attivo, ne fa la scheda; per i messaggi che non sono risposte da interpretare
lancia anche l'estrazione dei campi dello schema della campagna (20 ANR-R20).
"""
from datetime import datetime, timezone

from django.db import transaction

from aco.core import eventi
from aco.pratiche.models import MessaggioPec, MetadatiDocumento, TestoDocumento
from aco.risposte import documenti, motore, pacchetti
from aco.risposte import estrai_testo as et
from aco.risposte.oscura import oscura
from aco.risposte.testo import normalizza

SODDISFA = ("richiesta", "ripiego", "parziale", "no", "incerto")
CAMPI_CORREGGIBILI = ("che_cosa", "categoria", "titolo", "autore", "data", "protocollo", "cig", "voci_richieste",
                      "soddisfa", "voce_ripiego", "sintesi")


def da_descrivere(d) -> bool:
    """Ogni file con testo, tranne il corpo del messaggio stesso (il corpo di un'email allegata sì)."""
    return not d.contenitore and d.percorso != "corpo" and bool((d.testo or "").strip())


def richiesta_vuota() -> dict:
    return {"documenti": [], "contratti": [], "ripiego": []}


def _richiesta(m: MessaggioPec) -> dict:
    if m.pratica_id is None:
        return richiesta_vuota()
    from aco.risposte.interpreta import richiesta_di

    return richiesta_di(m)


def _data(v) -> str | None:
    from aco.risposte.schema_estrazione import data

    try:
        return data(v) if v else None
    except (ValueError, TypeError):
        return None


def valida(uscita: dict, testo: str, richiesta: dict) -> tuple[dict, list[str]]:
    """Scheda controllata dal software: citazioni alla lettera, CIG della pratica, voci e ripiego esistenti."""
    errori: list[str] = []
    d = {k: uscita.get(k) for k in ("che_cosa", "categoria", "titolo", "autore", "sintesi", "voce_ripiego")}
    d["che_cosa"] = str(d["che_cosa"] or "").strip()[:160]
    d["sintesi"] = str(d["sintesi"] or "").strip()[:600]
    if uscita.get("data"):
        d["data"] = _data(uscita["data"])
        if d["data"] is None:
            d["data_testo"] = str(uscita["data"])[:40]
    else:
        d["data"] = None
    prot = uscita.get("protocollo") if isinstance(uscita.get("protocollo"), dict) else None
    d["protocollo"] = {"numero": str(prot.get("numero") or "").strip() or None,
                       "data": _data(prot.get("data"))} if prot and prot.get("numero") else None
    cig_pratica = {str(k.get("cig", "")).upper() for k in richiesta.get("contratti") or [] if k.get("cig")}
    d["cig"] = []
    for c in uscita.get("cig") or []:
        c = str(c).upper().strip()
        if cig_pratica and c not in cig_pratica:
            errori.append(f"CIG non della pratica: {c}")
        elif c not in d["cig"]:
            d["cig"].append(c)
    n_voci = len(richiesta.get("documenti") or [])
    d["voci_richieste"] = []
    for v in uscita.get("voci_richieste") or []:
        try:
            v = int(v)
        except (TypeError, ValueError):
            continue
        if 1 <= v <= n_voci:
            d["voci_richieste"].append(v)
        else:
            errori.append(f"voce richiesta inesistente: {v}")
    d["soddisfa"] = uscita.get("soddisfa") if uscita.get("soddisfa") in SODDISFA else "incerto"
    ripiego = {normalizza(r["voce"]): r["voce"] for r in richiesta.get("ripiego") or []}
    if d["voce_ripiego"]:
        d["voce_ripiego"] = ripiego.get(normalizza(str(d["voce_ripiego"])))
        if d["voce_ripiego"] is None:
            errori.append("voce di ripiego inesistente")
    testo_n = normalizza(testo)
    d["citazioni"] = []
    for c in uscita.get("citazioni") or []:
        if str(c).strip() and normalizza(str(c)) in testo_n:
            d["citazioni"].append(str(c).strip()[:400])
        else:
            errori.append(f"citazione assente dal testo: {str(c)[:60]!r}")
    try:
        conf = min(1.0, max(0.0, float(uscita.get("confidenza", 0))))
    except (TypeError, ValueError):
        conf = 0.0
    d["confidenza"] = 0.0 if errori else conf
    return d, errori


def _evento(x: MetadatiDocumento, attore: str) -> None:
    p = x.messaggio.pratica
    eventi.scrivi("documento.descritto", attore=attore,
                  dati={"metadati_id": x.id, "messaggio_id": x.messaggio_id, "documento": f"D{x.documento.numero}",
                        "documento_sha256": x.documento.blob_id, "stato": x.stato},
                  pratica_id=p.id if p else None, ente_id=p.ente_id if p else None,
                  campagna_id=p.campagna_id if p else None)


def descrivi_messaggio(m: MessaggioPec) -> list[MetadatiDocumento]:
    """Idempotente: un file che ha già una scheda (della stessa versione dello strumento) non si ripete."""
    if m.direzione != "entrata" or not motore.disponibile():
        return []
    docs = documenti.del_messaggio(m)
    righe = {r.numero: r for r in TestoDocumento.objects.filter(messaggio=m, versione_strumento=et.VERSIONE)}
    pac = pacchetti.carica("descrivi")
    richiesta = _richiesta(m)
    p = m.pratica
    nomi = (p.richiedente.denominazione,) if p and p.richiedente_id else ()
    per_percorso = {d.percorso: d for d in docs}
    nuove = []
    for d in docs:
        r = righe.get(d.n)
        if r is None or not da_descrivere(d) or MetadatiDocumento.objects.filter(documento=r).exists():
            continue
        testo = oscura(d.testo, nomi)  # LLM-R24
        limite = pac.parametri.get("max_caratteri_input", 30000)
        dentro = d.percorso.rsplit("/", 1)[0] if "/" in d.percorso else ""
        while dentro and (dentro not in per_percorso or per_percorso[dentro].metodo == "p7m"):
            dentro = dentro.rsplit("/", 1)[0] if "/" in dentro else ""  # cartelle e .p7m non si nominano (D-32)
        contenitore = per_percorso.get(dentro)
        prompt = pac.componi(richiesta=richiesta, testo=testo[:limite],
                             documento={"id": f"D{d.n}", "nome": oscura(d.nome, nomi), "formato": d.metodo,
                                        "pagine": d.pagine, "dentro": oscura(contenitore.nome, nomi) if contenitore else ""})
        try:
            e = motore.chiama(pac, prompt)
        except Exception:  # noqa: BLE001 — rete o modello: il file resta da descrivere, si riprova col job
            continue
        dati, errori = valida(e.dati, testo[:limite], richiesta)
        errori = [*e.errori_schema, *errori]
        if e.errori_schema:
            dati["confidenza"] = 0.0
        dati.update({"schema": "aco.metadati-documento/1", "documento": f"D{d.n}", "documento_sha256": d.sha256,
                     "documento_nome": d.nome, "errori": errori[:30], "troncato": len(testo) > limite})
        with transaction.atomic():
            x = MetadatiDocumento.objects.create(messaggio=m, documento=r, chiamata=e.chiamata, dati=dati,
                                                 confidenza=dati["confidenza"], creata_il=datetime.now(timezone.utc))
            _evento(x, "sistema")
        nuove.append(x)
    return nuove


def corrente(r: TestoDocumento) -> MetadatiDocumento | None:
    """L'ultima riga del file: una correzione umana supera la proposta."""
    return MetadatiDocumento.objects.filter(documento=r).order_by("-id").first()


def correggi(r: TestoDocumento, utente, valori: dict, *, nota: str | None = None) -> MetadatiDocumento:
    """Correzione umana (come 05 LLM-R42): riga nuova con l'autore e confidenza 1; la proposta resta.

    Si possono indicare solo i campi di ``CAMPI_CORREGGIBILI``; quelli non indicati restano come nella riga
    corrente. CIG e voci si controllano come per l'LLM, le citazioni non servono (la persona ha letto il file)."""
    sconosciuti = set(valori) - set(CAMPI_CORREGGIBILI)
    if sconosciuti:
        raise ValueError(f"campi non correggibili: {', '.join(sorted(sconosciuti))}")
    if "soddisfa" in valori and valori["soddisfa"] not in SODDISFA:
        raise ValueError(f"soddisfa: uno fra {', '.join(SODDISFA)}")
    prima = corrente(r)
    base = dict(prima.dati) if prima else {"documento": f"D{r.numero}", "documento_sha256": r.blob_id,
                                           "documento_nome": r.nome, "soddisfa": "incerto", "citazioni": []}
    unito = {**base, **valori}
    if isinstance(unito.get("protocollo"), str):
        unito["protocollo"] = {"numero": unito["protocollo"], "data": None} if unito["protocollo"].strip() else None
    dati, errori = valida({**unito, "citazioni": [], "confidenza": 1.0}, "", _richiesta(r.messaggio))
    if errori:
        raise ValueError("; ".join(errori))
    dati.update({"schema": "aco.metadati-documento/1", "documento": f"D{r.numero}", "documento_sha256": r.blob_id,
                 "documento_nome": r.nome, "citazioni": base.get("citazioni") or [], "errori": [],
                 "proposta_id": prima.id if prima else None, "nota": (nota or "").strip()[:400] or None,
                 "confidenza": 1.0})
    with transaction.atomic():
        x = MetadatiDocumento.objects.create(messaggio=r.messaggio, documento=r, autore=utente, stato="corretta",
                                             dati=dati, confidenza=1.0, creata_il=datetime.now(timezone.utc))
        _evento(x, f"utente:{utente.id}")
    return x


def descrivi_tutti(limite: int = 100) -> dict:
    """Job ``risposte_descrivi``: registra i documenti dei messaggi in entrata, poi (con l'LLM) le schede mancanti."""
    from aco.risposte import estrai

    esito = {"registrati": 0, "descritti": 0, "errori": 0}
    nuovi = (MessaggioPec.objects.filter(direzione="entrata", eml_blob__isnull=False)
             .exclude(testi__versione_strumento=et.VERSIONE).order_by("id")[:limite])
    for m in nuovi:
        try:
            documenti.del_messaggio(m)
            esito["registrati"] += 1
        except Exception:  # noqa: BLE001 — un messaggio non blocca gli altri
            esito["errori"] += 1
    if not motore.disponibile():
        return esito
    ids = list(TestoDocumento.objects.filter(messaggio__direzione="entrata", versione_strumento=et.VERSIONE,
                                             caratteri__gt=0, metadati__isnull=True)
               .exclude(percorso="corpo").exclude(esito="contenitore")
               .values_list("messaggio_id", flat=True).distinct().order_by("messaggio_id")[:limite])
    for m in MessaggioPec.objects.filter(id__in=ids).select_related("pratica"):
        try:
            esito["descritti"] += len(descrivi_messaggio(m))
            # i campi dello schema anche per i messaggi che non passano dall'interpretazione (D-32, punto 3)
            if m.pratica_id and (m.tipo != "risposta_ente" or m.interpretazioni.exists()):
                estrai.estrai_messaggio(m)
        except Exception:  # noqa: BLE001
            esito["errori"] += 1
    return esito
