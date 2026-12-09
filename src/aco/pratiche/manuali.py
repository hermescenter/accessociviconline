# SPDX-License-Identifier: AGPL-3.0-or-later
"""Azioni manuali sulla pratica che non nascono da una classificazione (03 § 5): T08 (correzione del destinatario),
T14 (fine della sospensione), T16 (riformulazione), T22 (Garante sentito), T25 e T26 (difensore civico).

Colla sopra ``transita`` e ``termini``: CLI, web e demo chiamano queste, nessuna regola altrove.
"""
import re
from datetime import date, timedelta

from django.db import transaction

from aco.core import eventi
from aco.pratiche import termini
from aco.pratiche import transizioni as tr
from aco.pratiche.models import Scadenza


def riprendi_termine(p, fine: date | None = None, *, attore: str):
    """T14: l'ente comunica la fine della sospensione per controinteressati (predefinito oggi)."""
    try:
        termini.valida_sospensione(termini._inizio_sospensione(p), fine)
    except ValueError as e:
        raise tr.TransizioneNonAmmessa(f"{p.codice}: {e}") from e
    dettagli = {"sospensione_fine": fine.isoformat()} if fine else {}
    return tr.transita(p, "in_attesa_risposta", "ripresa_termine", attore=attore, dettagli=dettagli)


def garante_sentito(p, il: date | None = None, *, attore: str) -> Scadenza:
    """T22: il RPCT ha chiesto il parere del Garante; S2 += 10 giorni (parametro), stato invariato."""
    with transaction.atomic():  # IMMEDIATE: il controllo dello stato e la proroga sotto lo stesso blocco
        p.refresh_from_db()
        if p.stato != "riesame_inviato":
            raise tr.TransizioneNonAmmessa(f"{p.codice}: T22 solo da riesame_inviato (ora {p.stato})")
        s2 = Scadenza.objects.filter(pratica=p, tipo="riesame_rpct", stato="aperta").order_by("-id").first()
        if s2 is None:
            raise tr.TransizioneNonAmmessa(f"{p.codice}: nessuna scadenza del riesame aperta")
        if s2.regola.endswith("T22"):
            raise tr.TransizioneNonAmmessa(f"{p.codice}: proroga per il Garante già registrata")
        eventi.scrivi("pratica.garante_sentito", attore=attore,
                      dati={"transizione": "T22", "comunicato_il": (il or date.today()).isoformat(),
                            "giorni": termini.GARANTE},
                      pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id)
        Scadenza.objects.filter(id=s2.id).update(stato="sostituita")
        n = termini._crea(p, "riesame_rpct", s2.data_inizio, s2.giorni + termini.GARANTE,
                          regola=f"S2+{termini.GARANTE}, T22",
                          scade_il=termini.slitta(s2.scade_il + timedelta(days=termini.GARANTE)))
        Scadenza.objects.filter(id=s2.id).update(sostituita_da=n)
    return n


# ---------------------------------------------------------------- T08, T16, T25, T26 (lacune della demo, #21)

class NonAmmesso(tr.TransizioneNonAmmessa):
    pass


GIORNI_FRA_TENTATIVI = 7  # WF-R33: dopo un errore di invio, nessun nuovo tentativo verso lo stesso ente prima di 7 gg
GIORNI_DIFENSORE = 30     # S_dc e S_conf (03 § 6.1) [da verificare con la revisione legale]
_PEC = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)


def _ora(ora):
    from datetime import datetime, timezone

    return ora or datetime.now(timezone.utc)


def correggi_destinatario(p, pec: str, *, attore: str, fonte: str | None = None, ora=None):
    """T08: dopo un errore di invio la persona indica la PEC corretta (verificata, per esempio nella sezione
    Amministrazione trasparente); almeno 7 giorni dal tentativo precedente (WF-R33); nuovo messaggio ``richiesta``
    con lo stesso PDF approvato. Il nuovo invio prende di nuovo lo slot per ente (PEC-R56, D-07)."""
    from aco.core import archivio
    from aco.pec import invio
    from aco.pratiche import revisioni, seguiti
    from aco.pratiche.models import MessaggioPec

    ora = _ora(ora)
    pec = (pec or "").strip()
    if not _PEC.match(pec):
        raise NonAmmesso(f"{p.codice}: PEC non valida «{pec}»")
    with transaction.atomic():
        p.refresh_from_db()
        if p.stato != "errore_invio":
            raise NonAmmesso(f"{p.codice}: T08 solo da errore_invio (ora {p.stato})")
        if not p.pdf_blob_id:
            raise NonAmmesso(f"{p.codice}: manca il PDF approvato")
        prima = (MessaggioPec.objects.filter(pratica=p, direzione="uscita", tipo__in=invio.PRIMI_INVII)
                 .order_by("-id").first())
        quando = prima and (prima.smtp_iniziato_il or prima.inviato_il)
        if quando and ora - quando < timedelta(days=GIORNI_FRA_TENTATIVI):
            dal = termini.giorno(quando + timedelta(days=GIORNI_FRA_TENTATIVI))
            raise NonAmmesso(f"{p.codice}: nuovo tentativo possibile dal {dal:%d/%m/%Y} (WF-R33, 7 giorni)")
        vecchia = p.pec_destinatario
        tr.transita(p, "in_coda", "correzione_destinatario", attore=attore,
                    dettagli={"pec_prima": vecchia, "pec_dopo": pec, "fonte": fonte},
                    pec_destinatario=pec, motivo_instradamento=f"correzione manuale: {fonte or 'indicata da utente'}")
        m = invio.prepara(p, "richiesta", seguiti.CORPO["richiesta"].format(codice=p.codice), destinatario=pec,
                          allegati=[(f"{p.codice}.pdf", "application/pdf", archivio.leggi(p.pdf_blob_id))], ora=ora)
        m.tentativo = (prima.tentativo + 1) if prima else 1
        m.save(update_fields=["tentativo"])
        revisioni.aggiorna_flag(p)
    return m


def riformula(p, testo: str, *, attore: str, oggetto: str | None = None, ora=None):
    """T16: dopo la richiesta di chiarimenti la persona approva la riformulazione (WF-R05); nuovo messaggio
    ``riformulazione`` con il PDF della richiesta in allegato. Alla consegna nuova G0 e nuova S1 (WF-R25). Non
    prende lo slot per ente (LIM-R04); rispetta la finestra oraria come la richiesta."""
    from aco.core import archivio
    from aco.pec import invio

    testo = (testo or "").strip()
    if len(testo) < 20:
        raise NonAmmesso(f"{p.codice}: scrivi il testo della riformulazione (almeno 20 caratteri)")
    with transaction.atomic():
        p.refresh_from_db()
        if p.stato != "chiarimento_richiesto":
            raise NonAmmesso(f"{p.codice}: T16 solo da chiarimento_richiesto (ora {p.stato})")
        allegati = [(f"{p.codice}.pdf", "application/pdf", archivio.leggi(p.pdf_blob_id))] if p.pdf_blob_id else []
        tr.transita(p, "in_coda", "riformulazione_approvata", attore=attore)
        m = invio.prepara(p, "riformulazione", testo, oggetto=oggetto or f"Riformulazione - {p.oggetto}",
                          allegati=allegati, ora=_ora(ora))
        eventi.scrivi("pratica.approvazione", attore=attore,
                      dati={"tipo": "riformulazione", "sha256_eml": m.eml_blob_id, "messaggio_id": m.id},
                      pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id)
    return m


def difensore_civico(p, *, attore: str, difensore: str | None = None, il: date | None = None,
                     notificato: bool = False):
    """T25: ricorso al difensore civico **registrato** (non si invia da qui, WF-R06). Solo regioni ed enti locali
    (WF-R35, ``ente.ente_locale_o_regione``); serve il difensore competente (o quello del livello superiore) e la
    notifica del ricorso all'amministrazione (evento ``pratica.notifica_ricorso_amministrazione``). S_dc = deposito
    + 30 giorni."""
    from aco.pratiche.models import EnteRecapito

    il = il or date.today()
    with transaction.atomic():
        p.refresh_from_db()
        if p.stato not in ("riesame_da_decidere", "escalation_da_decidere"):
            raise NonAmmesso(f"{p.codice}: T25 solo da riesame_da_decidere o escalation_da_decidere (ora {p.stato})")
        if not p.ente.ente_locale_o_regione:
            raise NonAmmesso(f"{p.codice}: il difensore civico vale solo per regioni ed enti locali (WF-R35)")
        if not difensore:
            r = EnteRecapito.objects.filter(ente=p.ente, ruolo="difensore_civico", valido=True).first()
            difensore = r and (r.nome or r.pec)
        if not difensore:
            raise NonAmmesso(f"{p.codice}: indica il difensore civico competente (o quello del livello superiore, "
                             "WF-R35)")
        if not notificato:
            raise NonAmmesso(f"{p.codice}: il ricorso va notificato anche all'amministrazione (WF-R35)")
        tr.transita(p, "difensore_civico", "difensore_civico_registrato", attore=attore,
                    dettagli={"difensore": difensore, "depositato_il": il.isoformat()})
        eventi.scrivi("pratica.notifica_ricorso_amministrazione", attore=attore,
                      dati={"difensore": difensore, "notificato_il": il.isoformat(), "transizione": "T25"},
                      pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id)
        return termini._crea(p, "difensore_civico", il, GIORNI_DIFENSORE, regola="S_dc: ricorso + 30, T25")


ESITI_DIFENSORE = ("fondato", "infondato", "inammissibile")


def esito_difensore(p, esito: str, *, attore: str, il: date | None = None, nota: str | None = None):
    """T26: esito del difensore civico. Se dà ragione (``fondato``) l'ente ha 30 giorni per confermare il diniego
    (S_conf); senza conferma l'accesso è consentito (art. 5 c. 8) [da verificare con la revisione legale]."""
    if esito not in ESITI_DIFENSORE:
        raise NonAmmesso(f"esito del difensore civico non previsto: {esito} ({', '.join(ESITI_DIFENSORE)})")
    il = il or date.today()
    with transaction.atomic():
        p.refresh_from_db()
        if p.stato != "difensore_civico":
            raise NonAmmesso(f"{p.codice}: T26 solo da difensore_civico (ora {p.stato})")
        Scadenza.objects.filter(pratica=p, tipo="difensore_civico", stato="aperta").update(stato="rispettata")
        tr.transita(p, "escalation_da_decidere", "esito_difensore_civico", attore=attore,
                    dettagli={"esito": esito, "il": il.isoformat(), **({"nota": nota[:500]} if nota else {})})
        if esito == "fondato":
            return termini._crea(p, "difensore_civico", il, GIORNI_DIFENSORE,
                                 regola="S_conf: esito + 30, senza conferma del diniego accesso consentito, T26")
    return None
