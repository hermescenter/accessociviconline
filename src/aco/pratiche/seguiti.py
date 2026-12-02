# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pratica singola end-to-end (03, 10 § 4): anteprima, approvazione sullo sha256, accodamento
con il PDF unico, sollecito automatico, riesame (anche in blocco per i silenzi, D-05) e
istanza al titolare del potere sostitutivo per l'accesso semplice (WF-R34).

Gli invii veri li fa il job ``pec_invia`` (02); qui si preparano i messaggi in coda.
"""
from datetime import date, datetime, timezone

from django.db import transaction

from aco.core import archivio, eventi
from aco.pec import invio
from aco.pratiche import pdf as pdf_mod
from aco.pratiche import termini
from aco.pratiche import transizioni as tr
from aco.pratiche.models import EnteRecapito, MessaggioPec, Pratica, Scadenza

TIPO_TEMPLATE = {"generalizzato": "richiesta_generalizzato", "semplice": "richiesta_semplice"}
CORPO = {
    "richiesta": "Si trasmette in allegato la richiesta di accesso civico {codice}, sottoscritta, con i relativi "
                 "allegati.\nPer ogni comunicazione si prega di rispondere a questo indirizzo PEC citando il codice "
                 "{codice} nell'oggetto.",
    "sollecito": "Si trasmette in allegato il sollecito relativo alla richiesta di accesso civico {codice}.",
    "riesame": "Si trasmette in allegato la richiesta di riesame (art. 5, comma 7, d.lgs. 33/2013) relativa alla "
               "pratica {codice}.",
    "istanza_potere_sostitutivo": "Si trasmette in allegato l'istanza al titolare del potere sostitutivo "
                                  "relativa alla pratica {codice}.",
}
OGGETTO = {
    "richiesta": None,
    "sollecito": "Sollecito - richiesta di accesso civico",
    "riesame": "Richiesta di riesame al RPCT - accesso civico",
    "istanza_potere_sostitutivo": "Istanza al titolare del potere sostitutivo - accesso civico",
}


class NonAmmesso(Exception):
    pass


def _ora(ora):
    return ora or datetime.now(timezone.utc)


# ---------------------------------------------------------------- richiesta

def anteprima(pratica: Pratica, oggi: date | None = None) -> pdf_mod.Generato:
    """PDF-R02: genera il PDF che partirà e lo lega alla pratica (ogni modifica = nuovo sha256)."""
    if pratica.stato != "bozza":
        raise NonAmmesso(f"{pratica.codice}: anteprima solo in bozza (stato {pratica.stato})")
    g = pdf_mod.genera(pratica, TIPO_TEMPLATE[pratica.tipo_accesso], oggi=oggi)
    Pratica.objects.filter(id=pratica.id).update(pdf_blob=g.blob)
    pratica.pdf_blob = g.blob
    return g


def approva(pratica: Pratica, sha256: str, *, attore: str) -> Pratica:
    """T01: l'approvazione riguarda lo sha256 mostrato nell'anteprima (PDF-R02, WF-R60)."""
    pratica.refresh_from_db()
    if not pratica.pdf_blob_id:
        raise NonAmmesso("prima l'anteprima")
    if pratica.pdf_blob_id != sha256:
        raise NonAmmesso(f"sha256 diverso dall'anteprima attuale ({pratica.pdf_blob_id})")
    return tr.transita(pratica, "approvata", "approvazione_richiesta", attore=attore, dettagli={"sha256_pdf": sha256})


def accoda(pratica: Pratica, *, ora: datetime | None = None) -> MessaggioPec:
    """T02: controlla la via valida (FIR-R17) e mette in coda il messaggio con il PDF approvato."""
    pratica.refresh_from_db()
    if pratica.stato != "approvata":
        raise NonAmmesso(f"{pratica.codice}: si accoda solo una pratica approvata (stato {pratica.stato})")
    try:
        pdf_mod.via(pratica)  # documento scaduto dopo l'approvazione = invio bloccato (RICH-R02)
    except pdf_mod.ViaNonValida as e:
        eventi.scrivi("invio.rinviato", dati={"motivo": "via_non_valida", "dettaglio": str(e)},
                      pratica_id=pratica.id, ente_id=pratica.ente_id, campagna_id=pratica.campagna_id)
        raise
    with transaction.atomic():
        tr.transita(pratica, "in_coda", "accodamento", dettagli={"sha256_pdf": pratica.pdf_blob_id})
        return invio.prepara(pratica, "richiesta", CORPO["richiesta"].format(codice=pratica.codice),
                             allegati=[(f"{pratica.codice}.pdf", "application/pdf",
                                        archivio.leggi(pratica.pdf_blob_id))], ora=ora)


# ---------------------------------------------------------------- seguiti

def _date(p):
    s1 = Scadenza.objects.filter(pratica=p, tipo="risposta_ente").order_by("-id").first()
    g0 = termini.giorno(p.data_consegna) if p.data_consegna else None
    f = lambda d: d.strftime("%d/%m/%Y") if d else "[data]"  # noqa: E731
    return {"g0": f(g0), "s1": f(s1.scade_il if s1 else None)}


def destinatario_rpct(p) -> tuple[str, bool]:
    """WF-R32: RPCT dalla mappatura; altrimenti PEC IndicePA «alla c.a. del RPCT» con anomalia."""
    r = EnteRecapito.objects.filter(ente=p.ente, ruolo="rpct", valido=True, pec__isnull=False).order_by("-osservato_il").first()
    if r:
        return r.pec, True
    return p.ente.pec_istituzionale or p.pec_destinatario, False


def sollecito_inviato(p) -> bool:
    return MessaggioPec.objects.filter(pratica=p, direzione="uscita", tipo="sollecito").exists()


def sollecito_dovuto(p) -> bool:
    return termini.sollecito_abilitato(p) and p.stato == "in_attesa_risposta" and not sollecito_inviato(p)


_FALLITI = ("errore_invio", "non_accettato", "mancata_consegna", "virus")


def _in_corso(p, tipo) -> bool:
    return MessaggioPec.objects.filter(pratica=p, direzione="uscita", tipo=tipo).exclude(
        stato_pec__in=_FALLITI).exists()


def prepara(p: Pratica, tipo: str, *, ora: datetime | None = None, destinatario: str | None = None,
            attore: str = "sistema", **extra) -> MessaggioPec:
    """PDF del seguito (con firma, WF-R60) e messaggio in coda. Non consuma lo slot (WF-R30)."""
    ora = _ora(ora)
    blocco = extra.pop("blocco", False)
    with transaction.atomic():  # PDF, messaggio e approvazione insieme o niente
        template = {"sollecito": "sollecito", "riesame": "riesame",
                    "istanza_potere_sostitutivo": "istanza_potere_sostitutivo"}[tipo]
        allegati = []
        if tipo in ("riesame", "istanza_potere_sostitutivo") and p.pdf_blob_id:
            allegati.append(("Richiesta originaria", archivio.leggi(p.pdf_blob_id), "application/pdf"))
        dest = destinatario or p.pec_destinatario
        g = pdf_mod.genera(p, template, oggi=termini.giorno(ora), pec=dest, allegati=allegati, **_date(p), **extra)
        m = invio.prepara(p, tipo, CORPO[tipo].format(codice=p.codice), destinatario=dest,
                          oggetto=OGGETTO[tipo], ora=ora,
                          allegati=[(f"{p.codice}-{tipo}.pdf", "application/pdf", archivio.leggi(g.blob.sha256))])
        if attore != "sistema":  # WF-R05/WF-R09: evento di approvazione umana, anche per ogni pratica del blocco
            eventi.scrivi("pratica.approvazione", attore=attore,
                          dati={"tipo": tipo, "sha256_pdf": g.blob.sha256, "messaggio_id": m.id, "blocco": blocco},
                          pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id)
        return m


def riesame(p: Pratica, *, attore: str, ora: datetime | None = None, **extra) -> MessaggioPec:
    """T21 (approvazione umana, WF-R05): il passaggio a riesame_inviato avviene alla consegna."""
    p.refresh_from_db()
    if p.stato != "riesame_da_decidere":
        raise NonAmmesso(f"{p.codice}: riesame solo da riesame_da_decidere (stato {p.stato})")
    if p.tipo_accesso == "semplice":
        raise NonAmmesso(f"{p.codice}: accesso semplice, si usa il potere sostitutivo (WF-R34)")
    with transaction.atomic():  # IMMEDIATE: controllo dei doppioni e accodamento sotto lo stesso lock
        if _in_corso(p, "riesame"):
            raise NonAmmesso(f"{p.codice}: riesame già in corso")
        dest, mappato = destinatario_rpct(p)
        motivo = "silenzio" if p.esito_parziale == "silenzio" else "diniego"
        if extra.get("argomenti") is None:  # 17 CAT-R35: argomenti dal confronto con il ripiego, se c'è
            from aco.risposte import ripiego

            if arg := ripiego.argomenti_riesame(p):
                extra["argomenti"] = arg
        m = prepara(p, "riesame", ora=ora, destinatario=dest, attore=attore, motivo=motivo, **extra)
        if not mappato:
            eventi.scrivi("pec.anomalia", dati={"codice": "RPCT-NON-MAPPATO", "messaggio_id": m.id},
                          pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id,
                          riferimento=f"RPCT-NON-MAPPATO:{m.id}")
    return m


def silenzi_da_riesaminare(pratiche):
    """Candidati del riesame in blocco (D-05, WF-R09): mancate risposte dell'accesso generalizzato.
    Stessa selezione per web, CLI e API."""
    return pratiche.filter(stato="riesame_da_decidere", esito_parziale="silenzio",
                           tipo_accesso="generalizzato").order_by("id")


def riesame_in_blocco(pratiche, *, attore: str, ora: datetime | None = None) -> dict:
    """WF-R09 e D-05: solo le mancate risposte (silenzio); i dinieghi restano singoli."""
    esito = {"accodati": [], "esclusi": {}}
    for p in pratiche:
        if p.esito_parziale != "silenzio":
            esito["esclusi"][p.codice] = f"esito {p.esito_parziale}: riesame singolo"
            continue
        try:
            riesame(p, attore=attore, ora=ora, blocco=True)
            esito["accodati"].append(p.codice)
        except (NonAmmesso, pdf_mod.ViaNonValida) as e:
            esito["esclusi"][p.codice] = str(e)
    return esito


def potere_sostitutivo(p: Pratica, *, attore: str, destinatario: str | None = None,
                       ora: datetime | None = None) -> MessaggioPec:
    """WF-R34: accesso semplice dopo S1, istanza al titolare del potere sostitutivo (S_ps alla consegna)."""
    p.refresh_from_db()
    if p.tipo_accesso != "semplice":
        raise NonAmmesso(f"{p.codice}: il potere sostitutivo vale solo per l'accesso semplice")
    if p.stato not in ("in_attesa_risposta", "sollecitata", "riesame_da_decidere"):
        raise NonAmmesso(f"{p.codice}: stato {p.stato}")
    if not destinatario:
        r = EnteRecapito.objects.filter(ente=p.ente, ruolo="potere_sostitutivo", valido=True,
                                        pec__isnull=False).first()
        destinatario = r.pec if r else (p.ente.pec_istituzionale or p.pec_destinatario)
    with transaction.atomic():
        if _in_corso(p, "istanza_potere_sostitutivo"):
            raise NonAmmesso(f"{p.codice}: istanza al potere sostitutivo già in corso")
        return prepara(p, "istanza_potere_sostitutivo", ora=ora, destinatario=destinatario, attore=attore)


# ---------------------------------------------------------------- effetti delle ricevute di consegna

def alla_consegna(m: MessaggioPec, consegna: datetime):
    """Chiamata da ricezione alla ricevuta di avvenuta consegna di un messaggio in uscita."""
    p = m.pratica
    p.refresh_from_db()
    if m.tipo == "richiesta":
        termini.alla_consegna(p, consegna)
    elif m.tipo == "riesame" and p.stato == "riesame_da_decidere":
        tr.transita(p, "riesame_inviato", "riesame_consegnato", dettagli={"messaggio_id": m.id})  # T21
        termini.al_seguito_consegnato(p, "riesame", consegna)
    elif m.tipo == "istanza_potere_sostitutivo" and p.stato in ("in_attesa_risposta", "sollecitata",
                                                                  "riesame_da_decidere"):
        tr.transita(p, "potere_sostitutivo", "istanza_potere_sostitutivo_consegnata",
                    dettagli={"messaggio_id": m.id})  # PS1
        termini.al_seguito_consegnato(p, "istanza_potere_sostitutivo", consegna)
