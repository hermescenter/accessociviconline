# SPDX-License-Identifier: AGPL-3.0-or-later
"""Interpretazione delle risposte (05): LLM, regole deterministiche come segnale o decisione, effetti (03 WF-R45).

Il motore si sceglie con ``interpretazione_motore`` (05 LLM-R36b, decisione di Fabio del 7/12/2026):

- ``llm`` (predefinito): decide la proposta dell'LLM (pacchetto ``interpreta`` attivo, libreria ``llm`` con
  temperatura 0 e output vincolato, LLM-R37); le regole fisse girano lo stesso ma restano un **segnale**
  registrato (``segnale_regole``) per il confronto futuro (#8). Senza LLM disponibile la proposta delle regole
  è registrata ma non ha effetti: tutto va in revisione umana;
- ``regole+llm``: le regole classificano con certezza ricevute di protocollo e risposte automatiche, l'LLM il resto;
- ``regole``: nessuna chiamata all'LLM.

Gli effetti automatici valgono solo per ``ricevuta_protocollo``/``risposta_automatica`` sopra soglia (LLM-R40) e
con tutti i documenti leggibili; il resto lo conferma una persona (LLM-R41/R42), con una riga sua. Dopo la
classificazione, se la campagna ha uno schema di estrazione (spec 20), l'LLM estrae i campi di ogni documento.
"""
import re
from datetime import datetime, timezone

from django.conf import settings
from django.db import transaction

from aco.core import eventi
from aco.pratiche import transizioni as tr
from aco.pratiche.models import Interpretazione, MessaggioPec, Pratica, Revisione
from aco.risposte import registro
from aco.risposte.registro import AUTOMATICI, TESTO_MINIMO, apri_revisione, registra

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
    from aco.risposte import motore

    return motore.disponibile()


def motore_configurato() -> str:
    return settings.CONF.interpretazione_motore


def richiesta_di(m: MessaggioPec) -> dict:
    """La richiesta a cui l'ente risponde, per le istruzioni: voci, contratti, ripiego (senza dati personali)."""
    from aco.campagne import categorie

    p = m.pratica
    var = (p.variabili or {}) if p else {}
    contratti = var.get("contratti") or [{"cig": c} for c in var.get("cig") or []]
    return {"documenti": categorie.lista(var.get("documenti")),
            "contratti": [{"cig": str(k.get("cig", "")).upper(), "anno": k.get("anno")} for k in contratti],
            "ripiego": [{"motivo": v["motivo"], "voce": x} for v in categorie.ripiego_di(var) for x in v["serve"]]}


def chiama_llm(m: MessaggioPec):
    """Una chiamata con il pacchetto ``interpreta`` attivo: (dati, testo inviato, esito di ``motore.chiama``)."""
    from aco.risposte import motore

    testo = registro.input_di(m)[0]  # oscurato (LLM-R24)
    limite = registro.PACCHETTO.parametri.get("max_caratteri_input", 60000)
    troncato = len(testo) > limite
    prompt = registro.PACCHETTO.componi(testo=testo[:limite], richiesta=richiesta_di(m))
    e = motore.chiama(registro.PACCHETTO, prompt)
    dati = dict(e.dati)
    if e.errori_schema:
        dati.setdefault("tipo", "altro")
        dati["errori_schema"] = e.errori_schema
        dati["confidenza"] = 0.0
    if troncato:  # LLM-R63: un messaggio troncato non va mai in automatico
        dati["troncato"] = True
    return dati, testo, e


# ---------------------------------------------------------------- interpretazione di un messaggio

def interpreta(m: MessaggioPec) -> Interpretazione | None:
    """Idempotente: un messaggio già interpretato non si ripete. Restituisce la proposta registrata."""
    from aco.risposte import documenti
    from aco.risposte.estrai_testo import ILLEGGIBILI, componi

    if m.interpretazioni.exists() or m.pratica_id is None:
        return None
    docs = documenti.del_messaggio(m)  # 20 ANR-R01: documenti e testo registrati con sha256
    testo = componi(docs)
    illeggibili = [d for d in docs if d.esito in ILLEGGIBILI and d.percorso != "corpo"]
    if sum(len(d.testo.strip()) for d in docs if not d.contenitore) < TESTO_MINIMO:  # le intestazioni non contano
        apri_revisione(m, "testo_insufficiente" + (f" ({len(illeggibili)} documenti senza testo: "
                                                   f"{illeggibili[0].esito})" if illeggibili else ""))
        return None
    mot = motore_configurato()
    segnale = regole(testo)
    automatico = True
    if mot != "llm" and segnale is not None:  # regole o regole+llm: le regole decidono i casi certi
        i, _ = registra(m, segnale, fornitore="regole", tipo_fornitore="regole", modello="regole-v1", testo_inviato=testo)
    elif mot != "regole" and llm_disponibile():
        try:
            dati, inviato, e = chiama_llm(m)
            if segnale is not None:  # 05 LLM-R36b: le regole restano un segnale, per il confronto futuro
                dati["segnale_regole"] = {"tipo": segnale["tipo"], "confidenza": segnale["confidenza"]}
            i, _ = registra(m, dati, fornitore="llm", tipo_fornitore="llm", testo_inviato=inviato,
                            modello=e.chiamata.modello, chiamata=e.chiamata)
            automatico = not dati.get("troncato") and not e.errori_schema
        except Exception as ex:  # rete, modello, JSON: si ripiega senza perdere il messaggio
            i, _ = registra(m, {**(segnale or ripiego(testo)), "sintesi": f"LLM non disponibile ({type(ex).__name__})"},
                            fornitore="regole", tipo_fornitore="regole", modello="parole-chiave-v1", testo_inviato=testo)
            automatico = False
    else:
        proposta = segnale or ripiego(testo)
        if mot == "llm":
            proposta = {**proposta, "sintesi": "Segnale delle regole (motore llm senza LLM disponibile): non decide. "
                                               + proposta.get("sintesi", "")}
        i, _ = registra(m, proposta, fornitore="regole", tipo_fornitore="regole",
                        modello="regole-v1" if segnale else "parole-chiave-v1", testo_inviato=testo)
        automatico = mot != "llm"
    if illeggibili:  # 20 ANR-R04: con documenti senza testo nessun effetto automatico
        automatico = False
    if automatico and i.tipo in AUTOMATICI and (i.confidenza or 0) >= registro.soglia():
        applica(i, attore="sistema")
    else:
        motivo = f"proposta {i.tipo} ({i.confidenza:.2f})"
        if illeggibili:
            motivo += f"; testo_insufficiente in {len(illeggibili)} documenti ({', '.join(sorted({d.esito for d in illeggibili}))})"
        apri_revisione(m, motivo)
    if mot != "regole":
        try:
            from aco.risposte import estrai

            estrai.estrai_messaggio(m)
        except Exception:  # noqa: BLE001 — l'estrazione non blocca l'interpretazione (si ripete col job)
            pass
        try:
            from aco.risposte import descrivi

            descrivi.descrivi_messaggio(m)  # 20 § 2bis: scheda di ogni file (D-32)
        except Exception:  # noqa: BLE001 — si ripete col job risposte_descrivi
            pass
    try:  # 15: nelle campagne pubbliche, copia oscurata e proposta di pubblicazione (mai pubblica da sola)
        from aco.risposte import pubblica

        pubblica.prepara_messaggio(m)
    except Exception:  # noqa: BLE001 — l'oscuramento non blocca l'interpretazione (si ripete con la CLI)
        pass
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
    if i.tipo == "parere_garante":  # il RPCT ha chiesto il parere del Garante (art. 5 c. 7): niente merito
        tr.transita(p, p.stato_precedente, "parere_garante", attore=attore)  # T11
        if p.stato_precedente == "riesame_inviato":  # T22: S2 + 10 giorni
            from aco.pratiche import manuali, termini

            m = i.messaggio
            manuali.garante_sentito(p, termini.giorno(m.ricevuto_il) if m.ricevuto_il else None, attore=attore)
    elif p.stato_precedente == "riesame_inviato" and i.tipo not in AUTOMATICI:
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
    d, errori = registro.valida(nuovi, registro.input_di(m)[0], registro.contesto_di(m))
    if errori and any(not e.startswith(("citazione", "documento")) for e in errori):
        raise ValueError("; ".join(errori))
    d["confidenza"] = 1.0
    i = Interpretazione.objects.create(messaggio=m, autore=utente, tipo=d["tipo"], dati=d, confidenza=1.0,
                                       creata_il=datetime.now(timezone.utc))
    return applica(i, attore=f"utente:{utente.id}", dettagli=dettagli)
