# SPDX-License-Identifier: AGPL-3.0-or-later
"""Regole a tempo (02 § 10.1, PEC-R60), ogni 15 minuti: invii interrotti (PEC-R19),
A-ACC-30M e A-24H (01 PEC-R08: 24 h misurate fino all'ultima lettura IMAP riuscita)."""
from datetime import datetime, timedelta, timezone

from django.db import transaction
from django.db.models import F

from aco.core import eventi
from aco.pratiche import transizioni as tr
from aco.pratiche.models import MessaggioPec

INVIO_INCERTO = timedelta(minutes=40)  # 10 min + 30 min di attesa dell'accettazione (PEC-R19)


def _evento(m, ora, codice, **dati):
    p = m.pratica
    eventi.scrivi("pec.anomalia", avvenuto_il=ora, riferimento=f"{codice}:{m.message_id}",
                  dati={"codice": codice, "messaggio_id": m.id, "casella_id": m.casella_id, **dati},
                  pratica_id=p.id if p else None, ente_id=p.ente_id if p else None,
                  campagna_id=p.campagna_id if p else None)


def _revisione(m, ora, codice):
    from aco.pec.ricezione import DESCRIZIONE_ANOMALIA
    from aco.pratiche import revisioni

    m.richiede_revisione = True
    m.save(update_fields=["richiede_revisione", "stato_pec"])
    if m.pratica_id and not m.pratica.richiede_revisione:
        m.pratica.richiede_revisione = True
        m.pratica.save(update_fields=["richiede_revisione"])
    revisioni.apri("pec_anomalia", f"{codice}: {DESCRIZIONE_ANOMALIA[codice]}", pratica=m.pratica, messaggio=m, ora=ora)


def controlla(*, ora: datetime | None = None) -> dict:
    ora = ora or datetime.now(timezone.utc)
    conta = {"invio_incerto": 0, "a_acc_30m": 0, "a_24h": 0}
    uscita = MessaggioPec.objects.select_related("pratica", "casella").filter(direzione="uscita")
    # PEC-R19: 250 forse arrivato ma non registrato; mai reinvio automatico
    for m in uscita.filter(stato_pec="in_coda", smtp_iniziato_il__lt=ora - INVIO_INCERTO,
                           smtp_esito__isnull=True, richiede_revisione=False):
        with transaction.atomic():
            _revisione(m, ora, "INVIO-INCERTO")
            _evento(m, ora, "INVIO-INCERTO", smtp_iniziato_il=m.smtp_iniziato_il.isoformat())
        conta["invio_incerto"] += 1
    letta = uscita.filter(casella__ultima_lettura_imap_il__isnull=False)
    for m in letta.filter(stato_pec="inviato", inviato_il__lt=F("casella__ultima_lettura_imap_il") - timedelta(minutes=30)):
        if m.pratica_id is None:
            continue
        with transaction.atomic():
            prima = eventi.Evento.objects.count()
            _evento(m, ora, "A-ACC-30M")
            conta["a_acc_30m"] += eventi.Evento.objects.count() - prima
    for m in letta.filter(stato_pec__in=["inviato", "accettato", "preavviso_mancata_consegna"],
                          inviato_il__lt=F("casella__ultima_lettura_imap_il") - timedelta(hours=24)):
        with transaction.atomic():
            m.stato_pec = "senza_ricevuta_24h"
            _revisione(m, ora, "A-24H")
            _evento(m, ora, "A-24H")
            p = m.pratica
            if p is not None and m.tipo in ("richiesta", "riformulazione") and p.stato in ("inviata", "accettata"):
                tr.transita(p, "errore_invio", "timeout_ricevute_24h")  # T07
        conta["a_24h"] += 1
    return conta
