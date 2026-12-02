# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stati della casella (02 § 4.2) e prova della configurazione (PEC-R07)."""
import smtplib
from datetime import datetime, timezone

from django.db import transaction

from aco.core import eventi
from aco.pec import trasporto


def cambia_stato(casella, stato: str, motivo: str | None, *, attore: str = "sistema", dettaglio: str = "") -> None:
    """PEC-R03e: ogni passaggio scrive ``pec.casella_stato`` (la notifica arriva con M4/M6)."""
    with transaction.atomic():
        casella.refresh_from_db()
        da = casella.stato
        if da == stato and casella.motivo_sospensione == motivo:
            return
        if da == "dismessa":
            raise ValueError("una casella dismessa non cambia stato")
        casella.stato, casella.motivo_sospensione = stato, motivo
        if stato == "attiva":
            casella.pause_consecutive = 0
        casella.save(update_fields=["stato", "motivo_sospensione", "pause_consecutive"])
        eventi.scrivi("pec.casella_stato", attore=attore,
                      dati={"casella_id": casella.id, "da": da, "a": stato, "motivo": motivo,
                            "dettaglio": dettaglio[:500]})
    if stato in ("sospesa", "dismessa"):  # 04 SCH-R43: avviso e ridistribuzione sulle altre caselle del pool
        from aco.pec import pool

        pool.casella_sospesa(casella, motivo or stato)


def prova(casella) -> dict:
    """Login SMTP e IMAP, elenco cartelle, nessun invio. Esito in ``evento`` (PEC-R07).

    Se riesce e la casella era sospesa per credenziali, torna attiva (02 § 4.2).
    La password non compare mai nell'esito (criterio 8).
    """
    esito = {"casella_id": casella.id, "smtp": "ok", "imap": "ok", "cartelle": []}
    smtp = trasporto.ConnessioneSmtp(casella)
    try:
        smtp.apri()
    except trasporto.ErroreCredenziali as e:
        esito["smtp"] = f"credenziali rifiutate: {e}"
    except (OSError, smtplib.SMTPException) as e:
        esito["smtp"] = f"connessione non riuscita: {type(e).__name__}: {e}"
    finally:
        smtp.chiudi()
    try:
        mb = trasporto.apri_imap(casella)
        try:
            esito["cartelle"] = [f.name for f in mb.folder.list()]
        finally:
            mb.logout()
    except trasporto.ErroreCredenziali as e:
        esito["imap"] = f"credenziali rifiutate: {e}"
    except trasporto.ERRORI_RETE as e:
        esito["imap"] = f"connessione non riuscita: {type(e).__name__}: {e}"
    esito["ok"] = esito["smtp"] == "ok" and esito["imap"] == "ok"
    for k in ("smtp", "imap"):
        esito[k] = esito[k].replace(casella.password, "***") if casella.password else esito[k]
    with transaction.atomic():
        eventi.scrivi("pec.prova_casella", dati=esito)
        if esito["ok"]:
            casella.verificata_il = datetime.now(timezone.utc)
            casella.save(update_fields=["verificata_il"])
    if esito["ok"] and casella.stato == "sospesa" and casella.motivo_sospensione == "credenziali":
        cambia_stato(casella, "attiva", None, dettaglio="prova della casella riuscita")
    return esito
