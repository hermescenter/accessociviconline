# SPDX-License-Identifier: AGPL-3.0-or-later
"""Posta estranea alle pratiche (02 PEC-R23b): cancellazione del contenuto entro 24 h.

Impostazione DISATTIVATA di default (decisione di Fabio del 1/12/2026): il job gira ma non
fa nulla finché ``cancella_posta_estranea`` non è attiva (config.toml o
ACO_CANCELLA_POSTA_ESTRANEA=true). Restano sempre la riga ``messaggio_pec`` (mittente,
data, oggetto, UID) e la riga ``blob`` con lo sha256: si toglie solo il file.

«Estranea» = messaggio in entrata non collegato a nessuna pratica e senza pratiche
candidate; i messaggi «da smistare» con candidati restano (servono alla revisione umana).
"""
import logging
from datetime import datetime, timedelta, timezone

from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from aco.core import archivio
from aco.core.models import Evento
from aco.pratiche.models import MessaggioPec, RicevutaPec

log = logging.getLogger(__name__)
ATTESA = timedelta(hours=24)


def attiva() -> bool:
    from aco.core.impostazioni import interruttore

    return interruttore("cancella_posta_estranea")  # spenta di default; anche dall'interfaccia (M5)


def _con_candidati(m) -> bool:
    ev = Evento.objects.filter(tipo="pec.non_collegato", dati__messaggio_id=m.id).first()
    return bool(ev and ev.dati.get("candidati"))


def _blob_condiviso(sha: str, m) -> bool:
    """Lo stesso contenuto usato altrove (pratica, ricevuta, altro messaggio) non si tocca."""
    altri = MessaggioPec.objects.exclude(id=m.id)
    return (altri.filter(eml_blob_id=sha).exists() or altri.filter(postacert_blob_id=sha).exists()
            or RicevutaPec.objects.filter(eml_blob_id=sha).exists())


def _da_cancellare(campo: str) -> Q:
    """Il file del ``campo`` esiste ancora e non è usato da altri messaggi o ricevute."""
    sha = OuterRef(f"{campo}_id")
    altri = MessaggioPec.objects.exclude(id=OuterRef("id"))
    return (Q(**{f"{campo}__isnull": False, f"{campo}__cancellato_il__isnull": True})
            & ~Exists(altri.filter(eml_blob_id=sha)) & ~Exists(altri.filter(postacert_blob_id=sha))
            & ~Exists(RicevutaPec.objects.filter(eml_blob_id=sha)))


def estranei(ora: datetime):
    """Solo i messaggi con almeno un file ancora cancellabile: quelli con file condivisi non tornano ogni ora."""
    return (MessaggioPec.objects.filter(direzione="entrata", pratica__isnull=True, ricevuto_il__lte=ora - ATTESA)
            .filter(_da_cancellare("eml_blob") | _da_cancellare("postacert_blob")).order_by("id"))


def esegui(ora: datetime | None = None) -> dict:
    ora = ora or datetime.now(timezone.utc)
    if not attiva():
        return {"attiva": False, "cancellati": 0}
    n = 0
    for m in estranei(ora):
        if _con_candidati(m):
            continue
        with transaction.atomic():
            for sha in (m.eml_blob_id, m.postacert_blob_id):
                if sha and not _blob_condiviso(sha, m):
                    n += archivio.cancella(sha, motivo="posta_estranea_24h")
    if n:
        log.info("Posta estranea: %d file cancellati (PEC-R23b)", n)
    return {"attiva": True, "cancellati": n}
