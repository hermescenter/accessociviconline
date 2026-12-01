# SPDX-License-Identifier: AGPL-3.0-or-later
"""Transizioni della pratica (01 PRA-R01, 03 § 5): una sola tabella da cui nascono
la macchina a stati (python-statemachine) e il trigger ``trg_pratica_transizione``.

Se la tabella cambia serve una migrazione nuova: un test confronta il trigger nel
database con quello generato da qui.
"""
from statemachine import State, StateMachine
from statemachine.exceptions import TransitionNotAllowed

# Elenchi unici di 03 § 3.1 e § 3.2 (più potere_sostitutivo e annullata, 01 § 5.6)
STATI = ("bozza", "approvata", "in_coda", "inviata", "accettata", "consegnata", "errore_invio",
         "in_attesa_risposta", "da_classificare", "sospesa_controinteressati", "chiarimento_richiesto",
         "sollecitata", "riesame_da_decidere", "riesame_inviato", "potere_sostitutivo", "difensore_civico",
         "escalation_da_decidere", "chiusa", "annullata")
ESITI = ("accolta", "accolta_link", "parziale", "non_detenuto", "diniego_motivato", "diniego_non_motivato",
         "diniego_irragionevolezza", "differita", "rinviata_altro_ente", "silenzio", "ritirata",
         "non_consegnabile")

_PRIMA_DELL_INVIO = ("bozza", "approvata", "in_coda")
# Stati aperti dopo l'invio: prima dell'invio si annulla (PRA-R01), non si chiude
_APERTI_DOPO_INVIO = tuple(s for s in STATI if s not in _PRIMA_DELL_INVIO + ("chiusa", "annullata"))
# Sorgenti di T10 (messaggio dell'ente); potere_sostitutivo aggiunto per l'accesso semplice [da verificare]
_SORGENTI_T10 = ("in_coda", "inviata", "accettata", "in_attesa_risposta", "sollecitata",
                 "sospesa_controinteressati", "chiarimento_richiesto", "riesame_inviato",
                 "escalation_da_decidere", "potere_sostitutivo")

# (codice, sorgenti, destinazione). T11 (ritorno a stato_precedente), T22 e T27 (stato invariato)
# non sono qui: T11 è gestita a parte, le altre non cambiano stato.
TRANSIZIONI: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("T01", ("bozza",), "approvata"),
    ("T02", ("approvata",), "in_coda"),
    ("T03", ("in_coda",), "inviata"),
    ("T04", ("inviata",), "accettata"),
    ("T05a", ("inviata", "accettata"), "consegnata"),
    ("T05b", ("consegnata",), "in_attesa_risposta"),
    ("T06", ("inviata", "accettata"), "errore_invio"),  # anche T07
    ("T08", ("errore_invio",), "in_coda"),
    ("T09", ("errore_invio",), "chiusa"),
    ("T10", _SORGENTI_T10, "da_classificare"),
    ("T12", ("da_classificare",), "chiusa"),  # anche T18, T23 accolto
    ("T13", ("da_classificare",), "sospesa_controinteressati"),
    ("T14", ("sospesa_controinteressati",), "in_attesa_risposta"),
    ("T15", ("da_classificare",), "chiarimento_richiesto"),  # anche T17b
    ("T16", ("chiarimento_richiesto",), "in_coda"),
    ("T17", ("da_classificare",), "riesame_da_decidere"),  # anche T17c
    ("T19", ("in_attesa_risposta",), "sollecitata"),
    ("T20", ("in_attesa_risposta", "sollecitata"), "riesame_da_decidere"),
    ("T21", ("riesame_da_decidere",), "riesame_inviato"),
    ("T23", ("da_classificare",), "escalation_da_decidere"),
    ("T24", ("riesame_inviato",), "escalation_da_decidere"),
    ("T25", ("riesame_da_decidere", "escalation_da_decidere"), "difensore_civico"),
    ("T26", ("difensore_civico",), "escalation_da_decidere"),
    # T29 chiusura manuale (tranne inviata/accettata) e T30 ritiro (qualunque stato aperto dopo l'invio)
    ("T29", tuple(s for s in _APERTI_DOPO_INVIO if s not in ("inviata", "accettata")), "chiusa"),
    ("T30", ("inviata", "accettata"), "chiusa"),
    ("T31", ("chiusa",), "da_classificare"),
    ("T32", ("errore_invio",), "in_attesa_risposta"),
    # T33: errore SMTP definitivo (5xx o tentativi esauriti) prima di ogni ricevuta (Fabio, 1/12/2026)
    ("T33", ("in_coda",), "errore_invio"),
    ("ANN", _PRIMA_DELL_INVIO, "annullata"),  # PRA-R01
    # Accesso semplice (PRA-R05): dopo il silenzio il potere sostitutivo, non il riesame.
    # Nella tabella di 03 dalla versione 0.5 [da verificare con la revisione legale].
    ("PS1", ("in_attesa_risposta", "sollecitata", "riesame_da_decidere"), "potere_sostitutivo"),
    ("PS2", ("potere_sostitutivo",), "escalation_da_decidere"),
)
SOLO_GENERALIZZATO = frozenset({"riesame_inviato"})  # trg_pratica_semplice_no_riesame (PRA-R05)
SOLO_SEMPLICE = frozenset({"potere_sostitutivo"})

COPPIE = sorted({(da, a) for _, sorgenti, a in TRANSIZIONI for da in sorgenti})


class TransizioneNonAmmessa(Exception):
    pass


def _ammessa_per_tipo(model, target) -> bool:
    if target.value in SOLO_GENERALIZZATO:
        return model.tipo_accesso != "semplice"
    if target.value in SOLO_SEMPLICE:
        return model.tipo_accesso == "semplice"
    return True


def _torna_a_precedente(model, target) -> bool:
    return model.stato_precedente == target.value


def _costruisci_macchina():
    stati = {s: State(s, value=s, initial=(s == "bozza"), final=(s == "annullata")) for s in STATI}
    attributi = dict(stati)
    for codice, sorgenti, a in TRANSIZIONI:
        ev = None
        for da in sorgenti:
            t = stati[da].to(stati[a], cond=_ammessa_per_tipo)
            ev = t if ev is None else ev | t
        attributi[codice.lower()] = ev
    # T11: da_classificare torna allo stato precedente (ricevuta di protocollo)
    for da in _SORGENTI_T10:
        attributi[f"t11_{da}"] = stati["da_classificare"].to(stati[da], cond=_torna_a_precedente)
    return type("MacchinaPratica", (StateMachine,), attributi)


MacchinaPratica = _costruisci_macchina()


def _evento_per(da: str, a: str):
    for t in MacchinaPratica.states_map[da].transitions:
        if t.target.value == a:
            return t.event
    return None


def transita(pratica, nuovo_stato: str, causa: str, *, attore: str = "sistema", dettagli: dict | None = None,
             **campi):
    """Cambia stato in una transazione: verifica, evento ``pratica.stato_cambiato``, UPDATE.

    L'evento si scrive prima dell'UPDATE perché il trigger ``trg_pratica_stato_con_evento``
    controlla che l'ultimo evento della pratica descriva proprio questa transizione (EVT-R02).
    ``campi`` sono gli altri campi da aggiornare insieme (esito, chiusa_il, data_consegna...).
    """
    from django.db import transaction
    from django.utils import timezone

    from aco.core import eventi

    with transaction.atomic():
        pratica.refresh_from_db()
        da = pratica.stato
        macchina = MacchinaPratica(model=pratica, state_field="stato")
        ev = _evento_per(da, nuovo_stato)
        if ev is None:
            raise TransizioneNonAmmessa(f"{pratica.codice}: {da} -> {nuovo_stato} non ammessa")
        try:
            macchina.send(ev)
        except TransitionNotAllowed as e:
            raise TransizioneNonAmmessa(f"{pratica.codice}: {da} -> {nuovo_stato}: {e}") from e
        dettagli = dict(dettagli or {})
        if nuovo_stato == "sospesa_controinteressati":  # T13: inizio della sospensione (WF-R24)
            dettagli.setdefault("sospensione_inizio", timezone.localdate().isoformat())
        if nuovo_stato == "da_classificare":
            pratica.stato_precedente = da  # T10/T31
        if nuovo_stato == "chiusa":
            campi.setdefault("chiusa_il", timezone.now())
        elif da == "chiusa":  # T31 riapertura: l'esito precedente resta negli eventi
            campi.update(esito=None, chiusa_il=None)
        for k, v in campi.items():
            setattr(pratica, k, v)
        campagna = pratica.campagna
        eventi.scrivi("pratica.stato_cambiato", attore=attore,
                      dati={"da": da, "a": nuovo_stato, "causa": causa, "transizione": ev.upper(),
                            **dettagli},
                      pratica_id=pratica.id, campagna_id=pratica.campagna_id, ente_id=pratica.ente_id,
                      pubblico=bool(campagna and campagna.pubblica))
        pratica.save()
        if "sospesa_controinteressati" in (da, nuovo_stato):  # T13/T14 ricalcolano S1 (WF-R24)
            from aco.pratiche import termini
            termini.alla_transizione(pratica, da, nuovo_stato, dettagli)
    return pratica


def sql_trigger_transizione() -> str:
    """Trigger generato dalla tabella (01 PRA-R01, «aco schema genera-trigger»)."""
    valori = ",\n    ".join(f"('{da}','{a}')" for da, a in COPPIE)
    return (
        "CREATE TRIGGER trg_pratica_transizione BEFORE UPDATE OF stato ON pratica\n"
        "WHEN NEW.stato IS NOT OLD.stato\n"
        "  AND NOT (OLD.stato = 'da_classificare' AND NEW.stato IS OLD.stato_precedente)\n"
        f"  AND (OLD.stato, NEW.stato) NOT IN (VALUES\n    {valori})\n"
        "BEGIN SELECT RAISE(ABORT, 'TRANSIZIONE_NON_AMMESSA'); END;"
    )
