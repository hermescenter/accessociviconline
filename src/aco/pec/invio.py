# SPDX-License-Identifier: AGPL-3.0-or-later
"""Composizione e invio (02 § 5): Message-ID prima dell'invio, bytes serializzati una volta,
limiti per casella, pause per limite del fornitore, slot per ente, idempotenza.

Il dialogo SMTP sta in ``trasporto``; qui ci sono le regole e le scritture nel database.
"""
import logging
import random
import secrets
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime

from django.db import IntegrityError, transaction
from django.db.models import Q

from aco.core import archivio, eventi
from aco.pec import pool, taratura, trasporto
from aco.pec.caselle import cambia_stato
from aco.pec.finestra import ROMA, giorno_roma, in_finestra, prossima_apertura
from aco.pratiche import transizioni as tr
from aco.pratiche.models import CasellaPec, MessaggioPec, SlotInvio

log = logging.getLogger(__name__)

TIPI_USCITA = ("richiesta", "sollecito", "riesame", "istanza_potere_sostitutivo", "riformulazione",
               "segnalazione_anac")
# Richiesta e riformulazione (T16) aprono il termine dell'ente: stessi effetti sulla pratica (T03, T33), stessa
# finestra oraria; solo la richiesta prende lo slot per ente (LIM-R04).
PRIMI_INVII = ("richiesta", "riformulazione")
ATTESE_4XX = (5, 15)            # minuti fra i tentativi dopo un 4xx o un errore di rete (PEC-R18)
MAX_TENTATIVI = 3
PAUSE_FORNITORE = (5, 15, 45, 135)  # minuti (PEC-R18c), poi «domani all'apertura»
PAUSE_PER_SOSPENSIONE = 5       # PEC-R18e
A_SMTP_SOGLIA = 3               # errori 4xx/rete in 1 ora (02 § 4.2)


class InvioRifiutato(Exception):
    """Il trasporto rifiuta il messaggio (es. ``segnalazione_non_manuale``, PEC-R15b)."""


def _ora(ora):
    return ora or datetime.now(timezone.utc)


# ---------------------------------------------------------------- composizione (§ 5.1)

def prepara(pratica, tipo: str, testo: str, *, allegati=(), destinatario: str | None = None,
            oggetto: str | None = None, ora: datetime | None = None, manuale: bool = False) -> MessaggioPec:
    """Compone il messaggio, lo archivia e lo salva ``in_coda`` con il suo Message-ID (PEC-R10-R16).

    ``allegati``: sequenza di (nome, tipo_mime, bytes). Un solo destinatario (PEC-R15).
    """
    if tipo not in TIPI_USCITA:
        raise ValueError(f"tipo di uscita sconosciuto: {tipo}")
    if tipo == "segnalazione_anac" and not manuale:
        raise InvioRifiutato("segnalazione_non_manuale")  # PEC-R15b: solo dal comando manuale
    ora = _ora(ora)
    # CAM-R03b: la richiesta parte dalla casella della pratica; i seguiti preferibilmente dalla stessa, altrimenti da
    # un'altra casella di invio del pool. Il domicilio per le risposte è sempre la casella di ricezione (CAM-R03c).
    casella = pratica.casella if tipo == "richiesta" else pool.casella_seguito(pratica, ora)
    ricezione = pool.casella_ricezione(pratica)
    destinatario = (destinatario or pratica.pec_destinatario).strip()
    oggetto = oggetto or pratica.oggetto
    if f"[{pratica.codice}]" not in oggetto:
        oggetto = f"{oggetto} [{pratica.codice}]"  # PEC-R12
    msg = EmailMessage(policy=policy.default)
    msg["From"] = casella.indirizzo
    msg["To"] = destinatario
    msg["Reply-To"] = ricezione.indirizzo
    msg["Subject"] = oggetto
    msg["Date"] = format_datetime(ora)
    # corto (niente folding a 78 colonne) e unico: codice pratica + 64 bit casuali (PEC-R11)
    msg["Message-ID"] = f"<{pratica.codice.lower()}.{secrets.token_hex(8)}@{casella.indirizzo.rpartition('@')[2].lower()}>"
    msg["X-ACO-Pratica"] = pratica.codice
    msg["X-TipoRicevuta"] = casella.tipo_ricevuta
    msg.set_content(testo)
    for nome, mime, contenuto in allegati:
        principale, _, sotto = mime.partition("/")
        msg.add_attachment(contenuto, maintype=principale, subtype=sotto, filename=nome)
    dati = msg.as_bytes(policy=policy.SMTP)  # una sola serializzazione (PEC-R16)
    with transaction.atomic():
        blob = archivio.salva(dati, tipo_mime="message/rfc822", nome_origine=f"{pratica.codice}.eml",
                              privato=True, contiene_dati_personali=True)
        return MessaggioPec.objects.create(
            pratica=pratica, casella=casella, direzione="uscita", tipo=tipo, message_id=msg["Message-ID"],
            da=casella.indirizzo, a=destinatario, oggetto=oggetto, eml_blob=blob, stato_pec="in_coda")


# ---------------------------------------------------------------- limiti (PEC-R05)

def finestra_di(m):
    """Finestra oraria del messaggio: quella della campagna (limite ``finestra_oraria``) o quella dell'istanza."""
    p = m.pratica
    if p is None or p.campagna_id is None:
        return None
    return (p.campagna.limiti or {}).get("finestra_oraria")


def conteggi(casella, ora: datetime) -> dict:
    """Messaggi della casella con ``smtp_iniziato_il`` nell'ultimo minuto, ora e nel giorno (Europe/Rome)."""
    base = MessaggioPec.objects.filter(casella=casella, direzione="uscita", smtp_iniziato_il__isnull=False)
    inizio_giorno = datetime.combine(giorno_roma(ora), datetime.min.time(), tzinfo=ROMA)
    return {
        "minuto": base.filter(smtp_iniziato_il__gt=ora - timedelta(seconds=60)).count(),
        "ora": base.filter(smtp_iniziato_il__gt=ora - timedelta(minutes=60)).count(),
        "giorno": base.filter(smtp_iniziato_il__gte=inizio_giorno).count(),
    }


def limite_raggiunto(casella, ora: datetime) -> str | None:
    """Scala del primo limite raggiunto (``minuto``, ``ora``, ``giorno``) o None."""
    n = conteggi(casella, ora)
    for scala, massimo in (("minuto", casella.max_per_minuto), ("ora", casella.max_per_ora),
                           ("giorno", casella.max_per_giorno)):
        if massimo is not None and n[scala] >= massimo:
            return scala
    return None


def da_inviare(casella, ora: datetime):
    """Messaggi in coda pronti: mai quelli con un invio interrotto (PEC-R19)."""
    return (MessaggioPec.objects
            .filter(casella=casella, direzione="uscita", stato_pec="in_coda", richiede_revisione=False)
            .exclude(tipo="richiesta", pratica__campagna__stato="sospesa")  # SCH-R41: restano in coda
            .filter(Q(smtp_iniziato_il__isnull=True) | Q(smtp_esito__isnull=False))
            .filter(Q(prossimo_tentativo_il__isnull=True) | Q(prossimo_tentativo_il__lte=ora))
            .order_by("id"))


# ---------------------------------------------------------------- rinvii (16 § 14.1)

def rinviato(pratica, motivo: str, *, ora: datetime | None = None, data_prevista: str | None = None,
             **dati) -> bool:
    """Evento ``invio.rinviato`` **una volta** per pratica, motivo e data prevista dell'invio.

    Lo scheduler riprova a ogni giro (anche ogni minuto): prima l'evento si ripeteva finché lo slot per ente non si
    liberava (fino a 1440 eventi al giorno per pratica, lacuna della demo). Ora si scrive solo quando cambia il
    motivo o la data prevista. Restituisce True se l'ha scritto."""
    from aco.core.models import Evento

    for d in Evento.objects.filter(tipo="invio.rinviato", pratica_id=pratica.id).values_list("dati", flat=True):
        if d.get("motivo") == motivo and d.get("data_prevista") == data_prevista:
            return False
    eventi.scrivi("invio.rinviato", avvenuto_il=_ora(ora),
                  dati={"motivo": motivo, "data_prevista": data_prevista, **dati},
                  pratica_id=pratica.id, ente_id=pratica.ente_id, campagna_id=pratica.campagna_id)
    return True


def slot_libero_dal(m) -> str | None:
    """Primo giorno in cui lo slot per ente (o per la stessa PEC) si libera: ultimo slot + N giorni (LIM-R02)."""
    from django.db.models import Max

    from aco.core import impostazioni

    p = m.pratica
    ultimo = (SlotInvio.objects.filter(Q(ente_id=p.ente_id) | Q(pec_norm=m.a.strip().lower()))
              .aggregate(g=Max("giorno"))["g"])
    if ultimo is None:
        return None
    return (ultimo + timedelta(days=impostazioni.valore("giorni_fra_richieste_per_ente", 7))).isoformat()


# ---------------------------------------------------------------- invio di un lotto (§ 5.2)

def _evento(tipo, m, ora, **dati):
    p = m.pratica
    eventi.scrivi(tipo, avvenuto_il=ora, dati={"casella_id": m.casella_id, "messaggio_id": m.id,
                                               "message_id": m.message_id, **dati},
                  pratica_id=p.id if p else None, ente_id=p.ente_id if p else None,
                  campagna_id=p.campagna_id if p else None)


def _prenota_slot(m, ora) -> bool:
    """LIM-R01: slot nella transazione che precede subito l'SMTP; il trigger decide."""
    if m.tipo != "richiesta" or SlotInvio.objects.filter(messaggio=m).exists():
        return True  # LIM-R04 (seguiti senza slot) o slot già tenuto dopo una pausa (PEC-R18c)
    p = m.pratica
    try:
        with transaction.atomic():
            SlotInvio.objects.create(ente=p.ente, giorno=giorno_roma(ora), pratica=p, messaggio=m,
                                     pec_norm=m.a.strip().lower(), prenotato_il=ora)
        return True
    except IntegrityError as e:
        if "LIMITE_PER_ENTE" not in str(e):
            raise
        with transaction.atomic():
            rinviato(p, "LIMITE_PER_ENTE", ora=ora, data_prevista=slot_libero_dal(m), messaggio_id=m.id)
        return False


def _slot(m, stato):
    SlotInvio.objects.filter(messaggio=m).update(stato=stato)


def _esito_ok(m, ora, casella):
    with transaction.atomic():
        m.stato_pec, m.inviato_il, m.smtp_esito = "inviato", ora, "250"
        m.save(update_fields=["stato_pec", "inviato_il", "smtp_esito"])
        _slot(m, "usato")
        if casella.pause_consecutive:
            CasellaPec.objects.filter(id=casella.id).update(pause_consecutive=0)
            casella.pause_consecutive = 0
        _evento("pec.inviata", m, ora, sha256=m.eml_blob_id, tentativo=m.smtp_tentativi)
        if m.tipo in PRIMI_INVII and m.pratica.stato == "in_coda":
            tr.transita(m.pratica, "inviata", "invio_smtp_ok" if m.tipo == "richiesta" else "riformulazione_inviata")  # T03
        elif m.tipo == "sollecito" and m.pratica.stato == "in_attesa_risposta":
            tr.transita(m.pratica, "sollecitata", "sollecito_inviato")  # T19


def _errore_definitivo(m, ora, esito, codice_anomalia=None):
    with transaction.atomic():
        m.stato_pec, m.smtp_esito = "errore_invio", esito.descrizione
        m.save(update_fields=["stato_pec", "smtp_esito"])
        _slot(m, "non_partito")  # D-07: lo slot resta consumato
        if esito.tipo not in ("credenziali", "rete"):  # PEC-R05d: ogni rifiuto SMTP ferma la taratura
            taratura.segnale(m.casella, tipo=f"smtp_{esito.tipo}", risposta=esito.descrizione, ora=ora)
        _evento("pec.errore", m, ora, classe=esito.tipo, risposta=esito.descrizione, anomalia=codice_anomalia)
        if m.pratica_id:
            m.pratica.richiede_revisione = True
            m.pratica.save(update_fields=["richiede_revisione"])
            if m.tipo in PRIMI_INVII and m.pratica.stato == "in_coda":
                # T33 (Fabio, 1/12/2026): la pratica mostra l'errore; nessun ritentativo automatico (WF-R33)
                tr.transita(m.pratica, "errore_invio", "errore_smtp_definitivo",
                            dettagli={"messaggio_id": m.id, "risposta": esito.descrizione})


def _errore_temporaneo(m, ora, esito, casella):
    with transaction.atomic():
        m.smtp_esito = esito.descrizione
        if m.smtp_tentativi >= MAX_TENTATIVI:
            m.save(update_fields=["smtp_esito"])
            _errore_definitivo(m, ora, esito, "A-SMTP")
        else:
            prossimo = ora + timedelta(minutes=ATTESE_4XX[m.smtp_tentativi - 1])
            if m.tipo in PRIMI_INVII:
                prossimo = prossima_apertura(prossimo, finestra_di(m))  # PEC-R18, PEC-R20
            m.prossimo_tentativo_il = prossimo
            m.save(update_fields=["smtp_esito", "prossimo_tentativo_il"])
            _evento("pec.errore", m, ora, classe=esito.tipo, risposta=esito.descrizione,
                    prossimo_tentativo=prossimo.isoformat())
    if esito.tipo != "rete":  # PEC-R05d: un 4xx ferma la taratura; un guasto di rete no
        taratura.segnale(casella, tipo=f"smtp_{esito.tipo}", risposta=esito.descrizione, ora=ora)
    # A-SMTP sulla casella: 3 errori 4xx o di rete in 1 ora (i limiti del fornitore non contano)
    from aco.core.models import Evento
    n = Evento.objects.filter(tipo="pec.errore", avvenuto_il__gt=ora - timedelta(hours=1),
                              dati__casella_id=casella.id, dati__classe__in=["temporaneo", "rete"]).count()
    if n >= A_SMTP_SOGLIA and casella.stato == "attiva":
        cambia_stato(casella, "sospesa", "errori_smtp", dettaglio=f"{n} errori SMTP in 1 ora (A-SMTP)")


def _pausa_fornitore(m, ora, esito, casella, rng):
    """PEC-R18c-f: pausa della casella, messaggio e slot invariati."""
    with transaction.atomic():
        casella.refresh_from_db()
        n = casella.pause_consecutive + 1
        if n <= len(PAUSE_FORNITORE):
            minuti = PAUSE_FORNITORE[n - 1] * (1 + rng.uniform(-0.1, 0.1))
            fino = ora + timedelta(minutes=minuti)
        else:
            domani = datetime.combine(giorno_roma(ora) + timedelta(days=1), datetime.min.time(), tzinfo=ROMA)
            fino = prossima_apertura(domani)
        casella.pause_consecutive, casella.pausa_fino_a = n, fino
        casella.save(update_fields=["pause_consecutive", "pausa_fino_a"])
        # il tentativo non conta come fallito (PEC-R18c)
        m.smtp_esito, m.smtp_tentativi = esito.descrizione, m.smtp_tentativi - 1
        m.save(update_fields=["smtp_esito", "smtp_tentativi"])
        c = conteggi(casella, ora)
        eventi.scrivi("pec.limite_fornitore", avvenuto_il=ora, dati={
            "casella_id": casella.id, "codice": esito.codice, "risposta": esito.descrizione,
            "invii_minuto": c["minuto"], "invii_ora": c["ora"], "invii_giorno": c["giorno"],
            "pausa_fino_a": fino.isoformat(), "pause_consecutive": n})
    log.warning("casella %s in pausa fino a %s: i nuovi invii delle campagne vanno sulle altre caselle del pool",
                casella.indirizzo, fino.isoformat())  # SCH-R43
    taratura.segnale(casella, tipo="limite_fornitore", risposta=esito.descrizione, ora=ora)  # PEC-R05d
    if n >= PAUSE_PER_SOSPENSIONE:
        cambia_stato(casella, "sospesa", "limite_fornitore", dettaglio=f"{n} pause consecutive (PEC-R18e)")


def invia_casella(casella, *, ora: datetime | None = None, rng=random) -> dict:
    """Un giro dello scheduler per una casella: un lotto, una connessione, ≤ 20 messaggi."""
    ora = _ora(ora)
    stat = {"inviati": 0, "rinviati": 0, "errori": 0, "motivo_stop": None}
    casella.refresh_from_db()
    if casella.stato != "attiva":
        stat["motivo_stop"] = f"casella {casella.stato}"
        return stat
    if casella.pausa_fino_a and casella.pausa_fino_a > ora:
        stat["motivo_stop"] = "pausa"
        return stat
    massimo = 1 if casella.pause_consecutive else trasporto.MAX_PER_CONNESSIONE  # ripresa graduale (PEC-R18d)
    conn = None
    try:
        for m in list(da_inviare(casella, ora)[:massimo]):
            if m.tipo in PRIMI_INVII and not in_finestra(ora, finestra_di(m)):
                stat["rinviati"] += 1
                continue
            scala = limite_raggiunto(casella, ora)
            if scala:
                stat["motivo_stop"] = f"limite per {scala}"
                break
            if m.tipo in PRIMI_INVII and m.pratica.stato != "in_coda":
                stat["rinviati"] += 1
                continue
            if not _prenota_slot(m, ora):
                stat["rinviati"] += 1
                continue
            if conn is None:
                conn = trasporto.ConnessioneSmtp(casella)
                try:
                    conn.apri()
                except trasporto.ErroreCredenziali as e:
                    conn = None
                    cambia_stato(casella, "sospesa", "credenziali", dettaglio=str(e))
                    stat["motivo_stop"] = "credenziali"
                    break
                except trasporto.ERRORI_RETE as e:
                    conn = None
                    stat["motivo_stop"] = f"connessione: {type(e).__name__}"
                    break
            # Prima dell'SMTP: l'invio risulta iniziato (PEC-R19)
            with transaction.atomic():
                m.smtp_iniziato_il, m.smtp_esito = ora, None
                m.smtp_tentativi += 1
                m.prossimo_tentativo_il = None
                m.save(update_fields=["smtp_iniziato_il", "smtp_esito", "smtp_tentativi", "prossimo_tentativo_il"])
            esito = conn.invia(casella.indirizzo, m.a, archivio.leggi(m.eml_blob_id))
            if esito.tipo == "ok":
                _esito_ok(m, ora, casella)
                stat["inviati"] += 1
                continue
            stat["errori"] += 1
            if esito.tipo == "limite":
                _pausa_fornitore(m, ora, esito, casella, rng)
                stat["motivo_stop"] = "limite del fornitore"
                break
            if esito.tipo == "credenziali":
                m.smtp_esito = esito.descrizione
                m.smtp_tentativi -= 1
                m.save(update_fields=["smtp_esito", "smtp_tentativi"])
                cambia_stato(casella, "sospesa", "credenziali", dettaglio=esito.descrizione)
                stat["motivo_stop"] = "credenziali"
                break
            if esito.tipo == "definitivo":
                _errore_definitivo(m, ora, esito)
                continue
            _errore_temporaneo(m, ora, esito, casella)
            if esito.tipo == "rete":
                stat["motivo_stop"] = "rete"
                break
    finally:
        if conn is not None:
            conn.chiudi()
    return stat


def invia_tutte(*, ora: datetime | None = None) -> dict:
    """Le caselle attive che inviano (ruolo ``invio`` o ``invio_ricezione``, PEC-R03f)."""
    return {c.indirizzo: invia_casella(c, ora=ora)
            for c in CasellaPec.objects.filter(stato="attiva").exclude(ruolo="ricezione")}
