# SPDX-License-Identifier: AGPL-3.0-or-later
"""Interpretazione delle risposte (05): regole deterministiche, libreria «llm» facoltativa, effetti (03 WF-R45).

- prima le regole (LLM-R36): ricevute di protocollo e risposte automatiche riconosciute con certezza;
- poi, solo se ``llm_attivo = true`` (spenta di default) e l'extra ``[llm]`` è installato, la libreria
  ``llm`` (Simon Willison, Apache-2.0) con temperatura 0 e output vincolato allo schema (LLM-R37);
- senza LLM (ripiego): una proposta a parole chiave con confidenza bassa, che va sempre in revisione.
Gli effetti automatici valgono solo per ``ricevuta_protocollo``/``risposta_automatica`` sopra soglia
(LLM-R40); tutto il resto lo conferma una persona (LLM-R41/R42), con una riga ``interpretazione`` sua.
"""
import json
import re
import time
from datetime import datetime, timezone

from django.conf import settings
from django.db import transaction

from aco.core import eventi
from aco.pratiche import transizioni as tr
from aco.pratiche.models import Interpretazione, MessaggioPec, Pratica, Revisione
from aco.risposte import registro
from aco.risposte.registro import AUTOMATICI, ISTRUZIONI, SCHEMA, TESTO_MINIMO, apri_revisione, registra
from aco.risposte.testo import del_messaggio

# ---------------------------------------------------------------- regole (LLM-R36)

_PROTOCOLLO = re.compile(r"\b(protocollat[aoe]|assunt[aoe] al protocollo|registrat[aoe] al protocollo)\b[^.]{0,80}"
                         r"(n\.|numero|nr\.?)\s*([0-9][0-9/.\-]*)", re.I)
_AUTOMATICA = re.compile(r"(messaggio (generato|inviato) automaticamente|risposta automatica|"
                         r"casella non (è )?presidiata|non rispondere a questo messaggio)", re.I)
_PAROLE = (  # ripiego senza LLM: proposta debole, sempre in revisione
    ("diniego", r"\b(si nega|non (può essere|è) accolt|rigett|respint|diniego)"),
    ("controinteressati", r"controinteressat"),
    ("differimento", r"\bdiffer"),
    ("incompetenza", r"\b(non (è|risulta) competente|incompeten|rivolgersi a)"),
    ("chiarimenti", r"\b(si chiede di (precisare|specificare|integrare)|chiariment|documento di (identità|riconoscimento))"),
    ("link", r"https?://\S+"),
    ("documenti", r"\b(si trasmette|si trasmettono|in allegato|si allega|si allegano)"),
    ("richiesta_pagamento", r"\b(rimborso|costi di riproduzione|versamento)"),
)


def regole(testo: str) -> dict | None:
    """Classifica con certezza solo i casi senza ambiguità; altrimenti None."""
    if len(testo) < 1500:  # una ricevuta è breve; un testo lungo può contenere anche la decisione
        if (m := _PROTOCOLLO.search(testo)) and not re.search(r"\b(si nega|si trasmett|in allegato|diniego)", testo, re.I):
            return {"tipo": "ricevuta_protocollo", "citazioni": [m.group(0).strip()], "confidenza": 0.95,
                    "protocollo": {"numero": m.group(3), "data": None},
                    "sintesi": "Conferma di protocollazione della richiesta."}
        if m := _AUTOMATICA.search(testo):
            return {"tipo": "risposta_automatica", "citazioni": [m.group(0)], "confidenza": 0.95,
                    "sintesi": "Risposta automatica della casella dell'ente."}
    return None


def ripiego(testo: str) -> dict:
    for tipo, schema in _PAROLE:
        if m := re.search(schema, testo, re.I):
            return {"tipo": tipo, "citazioni": [m.group(0)], "confidenza": 0.4,
                    "sintesi": "Proposta a parole chiave (senza LLM): da verificare."}
    return {"tipo": "altro", "citazioni": [], "confidenza": 0.0, "sintesi": "Nessuna regola applicabile."}


# ---------------------------------------------------------------- libreria llm (extra)

def llm_disponibile() -> bool:
    if not settings.CONF.llm_attivo:
        return False
    try:
        import llm  # noqa: F401
    except ImportError:
        return False
    return True


def chiama_llm(testo: str) -> tuple[dict, str, str, int]:
    """Una chiamata con la libreria llm: (dati, testo inviato, uscita grezza, durata in ms)."""
    import llm

    modello = llm.get_model(settings.CONF.llm_modello) if settings.CONF.llm_modello else llm.get_model()
    prompt = (ISTRUZIONI / "istruzioni.md").read_text(encoding="utf-8").replace("{testo}", testo)
    inizio = time.monotonic()
    try:
        risposta = modello.prompt(prompt, schema=SCHEMA, temperature=0)
    except TypeError:  # modello senza opzione temperature
        risposta = modello.prompt(prompt, schema=SCHEMA)
    grezza = risposta.text()
    durata = int((time.monotonic() - inizio) * 1000)
    m = re.search(r"\{.*\}", grezza, re.S)
    return json.loads(m.group(0) if m else grezza), testo, grezza, durata


# ---------------------------------------------------------------- interpretazione di un messaggio

def interpreta(m: MessaggioPec) -> Interpretazione | None:
    """Idempotente: un messaggio già interpretato non si ripete. Restituisce la proposta registrata."""
    if m.interpretazioni.exists() or m.pratica_id is None:
        return None
    testo = del_messaggio(m)
    if len(testo.strip()) < TESTO_MINIMO:
        apri_revisione(m, "testo_insufficiente")
        return None
    dati = regole(testo)
    if dati is not None:
        i, _ = registra(m, dati, fornitore="regole", tipo_fornitore="regole", modello="regole-v1", testo_inviato=testo)
    elif llm_disponibile():
        try:
            dati, inviato, grezza, durata = chiama_llm(registro.input_di(m)[0])  # oscurato (LLM-R24)
            i, _ = registra(m, dati, fornitore="llm", tipo_fornitore="llm", testo_inviato=inviato,
                            modello=settings.CONF.llm_modello or "predefinito", uscita_grezza=grezza, durata_ms=durata)
        except Exception as e:  # rete, modello, JSON: si ripiega senza perdere il messaggio
            i, _ = registra(m, {**ripiego(testo), "sintesi": f"LLM non disponibile ({type(e).__name__})"},
                            fornitore="regole", tipo_fornitore="regole", modello="parole-chiave-v1", testo_inviato=testo)
    else:
        i, _ = registra(m, ripiego(testo), fornitore="regole", tipo_fornitore="regole", modello="parole-chiave-v1",
                        testo_inviato=testo)
    if i.tipo in AUTOMATICI and (i.confidenza or 0) >= registro.soglia():
        applica(i, attore="sistema")
    else:
        apri_revisione(m, f"proposta {i.tipo} ({i.confidenza:.2f})")
    return i


def interpreta_tutti(limite: int = 100) -> dict:
    esito = {"interpretati": 0, "errori": 0}
    q = MessaggioPec.objects.filter(direzione="entrata", tipo="risposta_ente", pratica__stato="da_classificare",
                                    interpretazioni__isnull=True).order_by("id")[:limite]
    for m in q:
        try:
            if interpreta(m):
                esito["interpretati"] += 1
        except Exception:  # un messaggio non blocca gli altri
            esito["errori"] += 1
    return esito


# ---------------------------------------------------------------- effetti (03 WF-R45)

ESITO_CHIUSURA = {"documenti": "accolta", "link": "accolta_link", "incompetenza": "rinviata_altro_ente"}


def _effetto(p: Pratica, i: Interpretazione, attore: str, dettagli: dict | None = None):
    if p.stato != "da_classificare":
        return
    d = i.dati
    if p.stato_precedente == "riesame_inviato" and i.tipo not in AUTOMATICI:
        tr.transita(p, "escalation_da_decidere", "risposta_riesame", attore=attore)  # T23
    elif i.tipo in AUTOMATICI:
        tr.transita(p, p.stato_precedente, "ricevuta_protocollo", attore=attore,
                    dettagli={"protocollo": d.get("protocollo")})  # T11
    elif i.tipo in ESITO_CHIUSURA:
        tr.transita(p, "chiusa", f"risposta_{i.tipo}", attore=attore, esito=ESITO_CHIUSURA[i.tipo])  # T12/T18
    elif i.tipo == "controinteressati":
        tr.transita(p, "sospesa_controinteressati", "controinteressati", attore=attore,
                    dettagli=dettagli)  # T13: sospensione_inizio/fine indicate dalla persona, se note
    elif i.tipo == "chiarimenti":
        tr.transita(p, "chiarimento_richiesto", "chiarimenti", attore=attore)  # T15
    elif i.tipo in ("diniego", "diniego_parziale", "differimento"):
        irr = registro.MOTIVI & set(d.get("motivi_diniego") or []) & {"richiesta_massiva", "richiesta_generica"}
        parziale = ("diniego_irragionevolezza" if irr else "parziale" if i.tipo == "diniego_parziale"
                    else "differita" if i.tipo == "differimento" else "diniego_motivato")
        tr.transita(p, "riesame_da_decidere", i.tipo, attore=attore, esito_parziale=parziale)  # T17 / T17c
    # richiesta_pagamento, altro: nessuna transizione, decide la persona dalla pratica


def applica(i: Interpretazione, *, attore: str, dettagli: dict | None = None) -> Interpretazione:
    """Applica una interpretazione (automatica o confermata) e chiude le revisioni del messaggio."""
    with transaction.atomic():
        m = i.messaggio
        Interpretazione.objects.filter(messaggio=m, applicata=True).update(applicata=False)
        Interpretazione.objects.filter(id=i.id).update(applicata=True)
        i.applicata = True
        p = m.pratica
        _effetto(p, i, attore, dettagli)
        ora = datetime.now(timezone.utc)
        for r in Revisione.objects.filter(messaggio=m, tipo="interpretazione").exclude(stato="chiusa"):
            Revisione.objects.filter(id=r.id).update(stato="chiusa", chiusa_il=ora, decisione=i.tipo)
            eventi.scrivi("revisione.chiusa", attore=attore, dati={"revisione_id": r.id, "decisione": i.tipo},
                          pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id)
        if not Revisione.objects.filter(pratica=p).exclude(stato="chiusa").exists():
            Pratica.objects.filter(id=p.id).update(richiede_revisione=False)
        c = p.campagna
        eventi.scrivi("risposta.classificata", attore=attore,
                      dati={"messaggio_id": m.id, "interpretazione_id": i.id, "tipo": i.tipo,
                            "motivi_diniego": i.dati.get("motivi_diniego", [])},
                      pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id,
                      pubblico=bool(c and c.pubblica))
    return i


def conferma(m: MessaggioPec, utente, *, dati: dict | None = None, dettagli: dict | None = None) -> Interpretazione:
    """Decisione umana (LLM-R42): conferma l'ultima proposta o la corregge; riga separata con l'autore.

    ``dettagli`` vanno nell'evento della transizione (T13: ``sospensione_inizio``/``sospensione_fine``, ISO).
    """
    proposta = m.interpretazioni.order_by("-id").first()
    if dati is None and proposta is None:
        raise ValueError("nessuna proposta da confermare: indica il tipo")
    base = dict(proposta.dati) if proposta else {}
    base.pop("errori_validazione", None)
    nuovi = {**base, **(dati or {}), "confidenza": 1.0}
    if dati and "citazioni" not in dati and proposta and dati.get("tipo") != proposta.tipo:
        nuovi["citazioni"] = []
    d, errori = registro.valida(nuovi, registro.input_di(m)[0])
    if errori and any(not e.startswith("citazione") for e in errori):
        raise ValueError("; ".join(errori))
    d["confidenza"] = 1.0
    i = Interpretazione.objects.create(messaggio=m, autore=utente, tipo=d["tipo"], dati=d, confidenza=1.0,
                                       creata_il=datetime.now(timezone.utc))
    return applica(i, attore=f"utente:{utente.id}", dettagli=dettagli)
