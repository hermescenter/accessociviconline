# SPDX-License-Identifier: AGPL-3.0-or-later
"""Segnalazione ad ANAC **preparata, mai inviata in automatico** (03 § 8, WF-R05, WF-R40..R45, 02 PEC-R15b).

``prepara`` registra la proposta (evento ``segnalazione.proposta``, codice ``SEG-AAAA-NNNN``), mette il segno sulle
pratiche che vi entrano (T27: ``segnalata_anac`` e riferimento, evento ``pratica.segnalazione_collegata``; lo stato
non cambia e una pratica chiusa **non** si riapre) e apre una revisione ``segnalazione_anac`` per chi deve decidere.
Nessun messaggio PEC: l'invio resta un'azione umana fuori da questo servizio (PEC-R15b: il trasporto rifiuta i
messaggi ``segnalazione_anac`` non manuali). Si chiama da web e CLI, mai da token API o MCP (API-R22).
"""
from datetime import datetime, timezone

from django.db import transaction

from aco.core import eventi
from aco.core.models import Evento
from aco.pratiche import revisioni
from aco.pratiche.models import Pratica

MOTIVI = ("silenzio_ente_e_rpct", "diniego_non_motivato", "inadempienza_sistema")  # 01 § 5.11, 03 § 8.1
STATI_AMMESSI = ("escalation_da_decidere", "chiusa")  # T27, 03 § 5


class NonAmmessa(Exception):
    pass


def _codice(ora: datetime) -> str:
    n = Evento.objects.filter(tipo="segnalazione.proposta").count() + 1
    return f"SEG-{ora.year}-{n:04d}"


def prepara(pratiche, motivo: str, *, attore: str, nota: str | None = None, ora: datetime | None = None) -> str:
    """Prepara la segnalazione per una o più pratiche (cumulativa per campagna, WF-R43) e restituisce il codice."""
    ora = ora or datetime.now(timezone.utc)
    if motivo not in MOTIVI:
        raise NonAmmessa(f"motivo non previsto: {motivo} ({', '.join(MOTIVI)})")
    pratiche = list(pratiche)
    if not pratiche:
        raise NonAmmessa("nessuna pratica")
    with transaction.atomic():
        for p in pratiche:
            p.refresh_from_db()
            if p.stato not in STATI_AMMESSI:
                raise NonAmmessa(f"{p.codice}: T27 solo da {' o '.join(STATI_AMMESSI)} (ora {p.stato})")
            if p.segnalata_anac:
                raise NonAmmessa(f"{p.codice}: già nella segnalazione {p.segnalazione_riferimento}")
        codice = _codice(ora)
        prima = pratiche[0]
        campagne = {p.campagna_id for p in pratiche}
        campagna_id = campagne.pop() if len(campagne) == 1 else None
        eventi.scrivi("segnalazione.proposta", attore=attore, avvenuto_il=ora,
                      dati={"codice": codice, "motivo": motivo, "pratiche": [p.codice for p in pratiche],
                            "tipo": "singola" if len(pratiche) == 1 else "cumulativa", "inviata": False,
                            **({"nota": nota[:500]} if nota else {})},
                      pratica_id=prima.id if len(pratiche) == 1 else None,
                      ente_id=prima.ente_id if len(pratiche) == 1 else None, campagna_id=campagna_id,
                      riferimento=codice)
        for p in pratiche:
            Pratica.objects.filter(id=p.id).update(segnalata_anac=True, segnalazione_riferimento=codice)
            eventi.scrivi("pratica.segnalazione_collegata", attore=attore, avvenuto_il=ora,
                          dati={"transizione": "T27", "segnalazione": codice, "motivo": motivo, "stato": p.stato},
                          pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id)
        revisioni.apri("segnalazione_anac",
                       f"segnalazione {codice} ({motivo}, {len(pratiche)} pratiche) preparata: rileggila, approvala "
                       "e inviala a mano; non parte mai da sola (03 § 8)",
                       pratica=prima, ora=ora)
    return codice
