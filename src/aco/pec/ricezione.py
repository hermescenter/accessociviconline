# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lettura IMAP, riconoscimento delle ricevute e correlazione alla pratica (02 § 6, § 7, § 9).

Ordine per ogni messaggio (PEC-R23): bytes nell'archivio (prima, fuori transazione: un
crash dopo il blob non perde nulla), poi in una transazione righe, eventi e
``ultimo_imap_uid``. La deduplicazione sta nei vincoli UNIQUE di 01: ``ricevuta_pec``
(casella, identificativo, tipo) e ``messaggio_pec`` (casella, chiave_entrata).
"""
import logging
from datetime import datetime, timezone

from django.db import transaction

from aco.core import archivio, eventi
from aco.pec import trasporto
from aco.pec.caselle import cambia_stato
from aco.pec.sbusta import chiavi_risposta, mittente, normalizza_msgid, sbusta
from aco.pratiche import revisioni, seguiti
from aco.pratiche import transizioni as tr
from aco.pratiche.models import CasellaPec, MessaggioPec, Pratica, RicevutaPec, SlotInvio

log = logging.getLogger(__name__)

# 01 PEC-R06: ricevuta -> stato_pec del messaggio inviato
STATO_DA_RICEVUTA = {
    "accettazione": "accettato", "non-accettazione": "non_accettato", "avvenuta-consegna": "consegnato",
    "preavviso-errore-consegna": "preavviso_mancata_consegna", "errore-consegna": "mancata_consegna",
    "rilevazione-virus": "virus",
}
FINALI = {"consegnato", "mancata_consegna", "non_accettato", "virus", "errore_invio"}
_RANGO = {"in_coda": 0, "inviato": 1, "accettato": 2, "senza_ricevuta_24h": 3, "preavviso_mancata_consegna": 3}
EVENTO_RICEVUTA = {"accettazione": "pec.accettata", "avvenuta-consegna": "pec.consegnata",
                   "non-accettazione": "pec.errore", "errore-consegna": "pec.errore",
                   "rilevazione-virus": "pec.errore"}
STATI_CHIUSI = ("chiusa", "annullata")
# Messaggi che aprono (o riaprono) il termine dell'ente: la richiesta e la riformulazione dopo i chiarimenti (T16,
# WF-R25: alla consegna nuova G0 e nuova S1). Hanno gli stessi effetti sulla pratica (T03-T06, T32, T33).
PRIMI_INVII = ("richiesta", "riformulazione")


def _nuovo_stato(attuale: str, nuovo: str) -> bool:
    """PEC-R55: transizioni monotone; uno stato finale non torna indietro."""
    if attuale in FINALI:
        return False
    if nuovo in FINALI:
        return True
    return _RANGO.get(nuovo, 0) > _RANGO.get(attuale, 0)


DESCRIZIONE_ANOMALIA = {  # 02 § 10
    "A-DEST": "consegnata a un indirizzo diverso dal destinatario: decidi se la consegna vale per il termine",
    "A-INDICEPA": "destinatario inesistente: la PEC di IndicePA va verificata",
    "DATICERT": "ricevuta senza daticert.xml",
    "A-NONPEC": "messaggio non certificato (busta di anomalia) arrivato sulla casella PEC",
    "INVIO-INCERTO": "invio interrotto dopo l'avvio dell'SMTP: verifica se è partito prima di ritentare",
    "A-24H": "nessuna ricevuta finale da oltre 24 ore",
}


def _data(iso: str | None, ripiego: datetime) -> datetime:
    return datetime.fromisoformat(iso) if iso else ripiego


def _evento(tipo, pratica, ora, dati, riferimento=None):
    eventi.scrivi(tipo, avvenuto_il=ora, dati=dati, riferimento=riferimento,
                  pratica_id=pratica.id if pratica else None, ente_id=pratica.ente_id if pratica else None,
                  campagna_id=pratica.campagna_id if pratica else None,
                  pubblico=bool(pratica and pratica.campagna and pratica.campagna.pubblica))


def _revisione(pratica):
    if pratica is not None and not pratica.richiede_revisione:
        pratica.richiede_revisione = True
        pratica.save(update_fields=["richiede_revisione"])


# ---------------------------------------------------------------- ricevute

def _ricevuta(casella, b, blob, ora, uid) -> str:
    """Ricevuta riconosciuta dai metadati della busta (X-Ricevuta, daticert.xml); nessuna verifica di firme (D-32)."""
    ident = b.daticert.get("id_pec") or f"sha256:{blob.sha256}"
    if RicevutaPec.objects.filter(casella=casella, identificativo_pec=ident, tipo=b.tipo).exists():
        return "duplicato"
    rif = b.riferimento
    m = (MessaggioPec.objects.select_related("pratica").filter(casella=casella, direzione="uscita", message_id=rif)
         .first() if rif else None)
    dc = _data(b.daticert.get("data_certificata"), ora)
    daticert_blob = archivio.salva(b.daticert_bytes or b"", tipo_mime="application/xml", nome_origine="daticert.xml")
    ric = RicevutaPec.objects.create(
        messaggio=m, casella=casella, tipo=b.tipo, riferimento_message_id=rif or "", identificativo_pec=ident,
        gestore_emittente=b.daticert.get("gestore"), data_certificata=dc, consegna=b.daticert.get("consegnato_a"),
        errore=b.daticert.get("errore"), errore_esteso=b.daticert.get("errore_esteso"),
        tipo_ricevuta=b.daticert.get("tipo_ricevuta") if b.daticert.get("tipo_ricevuta") in
        ("completa", "breve", "sintetica") else None,
        eml_blob=blob, daticert_blob=daticert_blob, ricevuta_il=ora)
    dati = {"casella_id": casella.id, "tipo": b.tipo, "identificativo_pec": ident, "riferimento": rif,
            "data_certificata": dc.isoformat(), "busta_sha256": blob.sha256,
            "problemi": b.problemi, "imap_uid": uid}
    if m is None:  # 01 PEC-R04: ricevuta orfana, revisione
        eventi.scrivi("pec.non_collegato", avvenuto_il=ora, dati={**dati, "motivo": "ricevuta_orfana"})
        revisioni.apri("ricevuta_orfana", f"ricevuta {b.tipo} senza messaggio inviato da ACO (riferimento {rif or '-'})",
                       ricevuta=ric, ora=ora)
        return "orfana"
    p = m.pratica
    anomalie = []
    if "daticert_mancante" in b.problemi:
        anomalie.append("DATICERT")
    if b.tipo == "avvenuta-consegna" and (b.daticert.get("consegnato_a") or "").lower() != m.a.lower():
        anomalie.append("A-DEST")  # PEC-R53
    if b.tipo == "errore-consegna" and (b.daticert.get("errore") or "") in ("no-dest", "no-dominio"):
        anomalie.append("A-INDICEPA")
    nuovo = STATO_DA_RICEVUTA.get(b.tipo)
    cambia = nuovo is not None and _nuovo_stato(m.stato_pec, nuovo)
    if m.stato_pec == "in_coda" and nuovo:  # invio interrotto dopo il 250 (PEC-R19): recupero
        m.inviato_il = m.inviato_il or dc
        m.smtp_esito = m.smtp_esito or "250 (recuperato dalla ricevuta)"
        SlotInvio.objects.filter(messaggio=m, stato="prenotato").update(stato="usato")
        if m.tipo in PRIMI_INVII and p.stato == "in_coda":
            tr.transita(p, "inviata", "invio_recuperato_da_ricevuta")
    if cambia:
        m.stato_pec = nuovo
    if anomalie:
        m.richiede_revisione = True
    m.save()
    _evento(EVENTO_RICEVUTA.get(b.tipo, "pec.ricevuta"), p, ora,
            {**dati, "messaggio_id": m.id, "stato_pec": m.stato_pec, "anomalie": anomalie}, riferimento=ident)
    for a in anomalie:
        _evento("pec.anomalia", p, ora, {"codice": a, "messaggio_id": m.id, "identificativo_pec": ident},
                riferimento=f"{a}:{ident}")
    for a in anomalie:  # 02 § 10: ogni anomalia che chiede una decisione apre una revisione
        revisioni.apri("pec_anomalia", f"{a}: {DESCRIZIONE_ANOMALIA.get(a, a)}", pratica=p, messaggio=m, ora=ora)
    if not cambia or p is None:
        return "registrata"
    if m.tipo not in PRIMI_INVII:
        if nuovo == "consegnato":  # riesame (T21, S2) e potere sostitutivo (PS1, S_ps)
            seguiti.alla_consegna(m, dc)
        return "registrata"
    # Effetti sulla pratica (03 T04, T05, T06, T32)
    p.refresh_from_db()
    if nuovo == "accettato" and p.stato == "inviata":
        tr.transita(p, "accettata", "pec_accettazione")
    elif nuovo == "consegnato":
        if p.stato in ("inviata", "accettata"):
            tr.transita(p, "consegnata", "pec_consegna", data_consegna=dc)
            tr.transita(p, "in_attesa_risposta", "pec_consegna")
            seguiti.alla_consegna(m, dc)  # G0, S1, Ssoll (WF-R04)
        elif p.stato == "errore_invio":
            tr.transita(p, "in_attesa_risposta", "pec_consegna_tardiva", data_consegna=dc)  # T32
            seguiti.alla_consegna(m, dc)
            _evento("pec.anomalia", p, ora, {"codice": "RICEVUTA-TARDIVA", "messaggio_id": m.id},
                    riferimento=f"tardiva:{ident}")
    elif nuovo in ("non_accettato", "mancata_consegna", "virus"):
        SlotInvio.objects.filter(messaggio=m).update(
            stato="non_partito" if nuovo == "non_accettato" else "fallito_consegna")
        if p.stato in ("inviata", "accettata"):
            tr.transita(p, "errore_invio", f"pec_{nuovo}")  # T06; nessun nuovo invio automatico (PEC-R56)
        _revisione(p)
    return "registrata"


# ---------------------------------------------------------------- risposte e altri messaggi

def correla(casella, b) -> tuple[Pratica | None, str, list]:
    """PEC-R50-R52: (pratica, livello, candidati)."""
    k = chiavi_risposta(b)
    for rif in k["riferimenti"]:  # chiave 3, su tutte le caselle del richiedente (PEC-R50b: invio e ricezione separate)
        m = MessaggioPec.objects.filter(casella__richiedente_id=casella.richiedente_id, direzione="uscita",
                                        message_id=rif).first()
        if m and m.pratica_id:
            return m.pratica, "forte", []
    for codice in k["codici"]:  # chiave 4
        p = Pratica.objects.filter(codice=codice, casella__richiedente_id=casella.richiedente_id).first()
        if p:
            return p, "forte", []
    da = mittente(b)
    if da:  # chiave 5: una sola pratica aperta del richiedente verso quel mittente
        aperte = list(Pratica.objects.filter(richiedente_id=casella.richiedente_id, pec_destinatario__iexact=da)
                      .exclude(stato__in=STATI_CHIUSI + ("bozza", "approvata")))
        if len(aperte) == 1:
            return aperte[0], "debole", []
        if aperte:
            return None, "nessuna", [p.codice for p in aperte]
    return None, "nessuna", []


def _entrata(casella, b, blob, ora, uid) -> str:
    chiave = b.daticert.get("id_pec") or f"sha256:{blob.sha256}"
    if MessaggioPec.objects.filter(casella=casella, chiave_entrata=chiave).exists():
        return "duplicato"
    pratica, livello, candidati = correla(casella, b)
    tipo = {"posta-certificata": "risposta_ente", "posta-ordinaria": "posta_ordinaria"}.get(b.tipo, "non_riconosciuto")
    postacert = archivio.salva(b.postacert, tipo_mime="message/rfc822", nome_origine="postacert.eml",
                               privato=True, contiene_dati_personali=True) if b.postacert else None
    m = MessaggioPec.objects.create(
        pratica=pratica, casella=casella, direzione="entrata", tipo=tipo,
        message_id=normalizza_msgid(b.intestazioni.get("Message-ID")), chiave_entrata=chiave,
        da=mittente(b) or "", a=casella.indirizzo, oggetto=chiavi_risposta(b)["oggetto"] or b.intestazioni.get("Subject", ""),
        eml_blob=blob, postacert_blob=postacert, stato_pec="ricevuto",
        ricevuto_il=ora, imap_uid=uid, richiede_revisione=livello in ("debole", "nessuna"))
    dati = {"casella_id": casella.id, "messaggio_id": m.id, "tipo": tipo, "correlazione": livello,
            "busta_sha256": blob.sha256, "problemi": b.problemi}
    if pratica is None:
        eventi.scrivi("pec.non_collegato", avvenuto_il=ora,
                      dati={**dati, "motivo": "messaggio_non_collegato", "candidati": candidati})
        motivo = (f"{tipo} da {m.da or 'mittente sconosciuto'} senza pratica"
                  + (f": candidate {', '.join(candidati[:10])}" if candidati else ""))
        revisioni.apri("messaggio_non_collegato", motivo, messaggio=m, ora=ora)  # 01 PEC-R05
        return "da_smistare"
    _evento("risposta.ricevuta", pratica, ora, dati, riferimento=chiave)
    if b.tipo == "errore":
        _evento("pec.anomalia", pratica, ora, {"codice": "A-NONPEC", "messaggio_id": m.id}, riferimento=f"A-NONPEC:{chiave}")
        revisioni.apri("pec_anomalia", f"A-NONPEC: {DESCRIZIONE_ANOMALIA['A-NONPEC']}", pratica=pratica, messaggio=m,
                       ora=ora)
    if livello == "debole":  # PEC-R52: non avanza senza conferma umana
        revisioni.apri("messaggio_non_collegato",
                       f"collegamento debole: unica pratica aperta verso {m.da} (PEC-R52), da confermare",
                       pratica=pratica, messaggio=m, ora=ora)
        return "collegato_debole"
    avanza(pratica)
    return "collegato"


def avanza(pratica) -> None:
    """Effetto di un messaggio dell'ente collegato a una pratica: T31 se chiusa, T10 se aperta, altrimenti
    revisione (la pratica è già da classificare o in uno stato senza T10)."""
    pratica.refresh_from_db()
    if pratica.stato == "chiusa":  # T31, decisione di Fabio del 1/12/2026
        tr.transita(pratica, "da_classificare", "riapertura")
    elif pratica.stato != "da_classificare" and any(pratica.stato == s for s in tr._SORGENTI_T10):
        tr.transita(pratica, "da_classificare", "messaggio_ente")  # T10
    else:
        _revisione(pratica)


def elabora(casella, dati: bytes, *, uid: int | None = None, ora: datetime | None = None) -> str:
    """Idempotente (PEC-R25): lo stesso messaggio due volte produce una riga e un evento."""
    ora = ora or datetime.now(timezone.utc)
    blob = archivio.salva(dati, tipo_mime="message/rfc822", nome_origine=f"imap-{uid}.eml",
                          privato=True, contiene_dati_personali=True)
    b = sbusta(dati)
    with transaction.atomic():
        if b.e_ricevuta:
            esito = _ricevuta(casella, b, blob, ora, uid)
        else:
            esito = _entrata(casella, b, blob, ora, uid)
        if uid is not None:
            CasellaPec.objects.filter(id=casella.id).update(ultimo_imap_uid=uid)
    return esito


# ---------------------------------------------------------------- lettura di una casella

def leggi_casella(casella, *, ora: datetime | None = None) -> dict:
    """Polling per UID (PEC-R21, R22). IDLE è rinviato: con polling a 2 minuti basta il job huey."""
    ora = ora or datetime.now(timezone.utc)
    stat = {"letti": 0, "esiti": {}}
    casella.refresh_from_db()
    if not leggibile(casella):
        stat["errore"] = f"casella {casella.stato}"
        return stat
    try:
        mb = trasporto.apri_imap(casella)
    except trasporto.ErroreCredenziali as e:
        cambia_stato(casella, "sospesa", "credenziali", dettaglio=f"IMAP: {e}")  # PEC-R24b
        stat["errore"] = "credenziali"
        return stat
    except trasporto.ERRORI_RETE as e:
        with transaction.atomic():
            eventi.scrivi("casella.illeggibile", dati={"casella_id": casella.id, "errore": f"{type(e).__name__}: {e}"[:500]})
        stat["errore"] = "illeggibile"
        return stat
    try:
        cartella = (casella.cartelle or {}).get("in", "INBOX")
        uidvalidity = mb.folder.status(cartella, ["UIDVALIDITY"])["UIDVALIDITY"]
        ultimo = casella.ultimo_imap_uid or 0
        if casella.ultimo_imap_uidvalidity is not None and casella.ultimo_imap_uidvalidity != uidvalidity:
            with transaction.atomic():  # PEC-R24c: si riscarica tutto, i duplicati li scartano i vincoli
                eventi.scrivi("pec.uidvalidity_cambiato", dati={
                    "casella_id": casella.id, "prima": casella.ultimo_imap_uidvalidity, "dopo": uidvalidity,
                    "ultimo_uid_prima": ultimo})
            ultimo = 0
        CasellaPec.objects.filter(id=casella.id).update(ultimo_imap_uidvalidity=uidvalidity, ultimo_imap_uid=ultimo)
        uids = sorted(u for u in (int(x) for x in mb.uids(f"UID {ultimo + 1}:*")) if u > ultimo)
        for uid in uids:
            dati = trasporto.scarica(mb, uid)
            if dati is None:
                continue
            esito = elabora(casella, dati, uid=uid, ora=ora)
            stat["letti"] += 1
            stat["esiti"][esito] = stat["esiti"].get(esito, 0) + 1
        CasellaPec.objects.filter(id=casella.id).update(ultima_lettura_imap_il=ora)
    except trasporto.ERRORI_RETE as e:
        with transaction.atomic():
            eventi.scrivi("casella.illeggibile", dati={"casella_id": casella.id, "errore": f"{type(e).__name__}: {e}"[:500]})
        stat["errore"] = "illeggibile"
    finally:
        try:
            mb.logout()
        except Exception:  # noqa: BLE001
            pass
    return stat


def leggibile(casella) -> bool:
    """PEC-R21b (D-27): si leggono **tutte** le caselle, di invio e di ricezione (le ricevute arrivano al mittente,
    alcuni enti rispondono al mittente); anche una casella sospesa per i limiti di invio o per errori SMTP, perché
    la sospensione dell'invio non deve far perdere risposte. Non si legge una casella dismessa o con le credenziali
    rifiutate."""
    return casella.stato == "attiva" or (casella.stato == "sospesa" and casella.motivo_sospensione != "credenziali")


def leggi_tutte(*, ora: datetime | None = None) -> dict:
    return {c.indirizzo: leggi_casella(c, ora=ora) for c in CasellaPec.objects.exclude(stato="dismessa")
            if leggibile(c)}

