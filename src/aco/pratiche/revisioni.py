# SPDX-License-Identifier: AGPL-3.0-or-later
"""Coda di revisione umana (01 § 5.10, 08 § 8.1) per ciò che non è un'interpretazione: ricevute orfane
(01 PEC-R04), posta non collegata o collegata in modo debole (PEC-R05, 02 PEC-R52), anomalie PEC (02 § 10),
scadenze che chiedono una decisione (03 WF-R53), segnalazioni ANAC preparate (03 § 8).

Una revisione si apre una sola volta per lo stesso oggetto e motivo (idempotente: il job che la apre gira ogni
15 minuti) e si chiude con una decisione e un evento. ``pratica.richiede_revisione`` resta acceso finché la pratica
ha revisioni aperte. Le interpretazioni hanno il loro registro (``aco.risposte.registro.apri_revisione``).
"""
from datetime import datetime, timezone

from django.db import transaction

from aco.core import eventi
from aco.pratiche.models import Pratica, Revisione


class NonDecidibile(Exception):
    pass


def apri(tipo: str, motivo: str, *, pratica=None, messaggio=None, ricevuta=None, campagna=None,
         ora: datetime | None = None) -> Revisione:
    """Apre (o ritrova, se già aperta per lo stesso oggetto e motivo) una revisione di ``tipo``."""
    if tipo not in Revisione.TIPI or tipo == "interpretazione":
        raise ValueError(f"tipo di revisione non ammesso qui: {tipo}")
    ora = ora or datetime.now(timezone.utc)
    if pratica is None and messaggio is not None and messaggio.pratica_id:
        pratica = messaggio.pratica
    if campagna is None and pratica is not None:
        campagna = pratica.campagna
    with transaction.atomic():
        esistente = Revisione.objects.filter(tipo=tipo, motivo=motivo, pratica=pratica, messaggio=messaggio,
                                             ricevuta=ricevuta).exclude(stato="chiusa").first()
        if esistente:
            return esistente
        r = Revisione.objects.create(tipo=tipo, pratica=pratica, messaggio=messaggio, ricevuta=ricevuta,
                                     campagna=campagna, motivo=motivo, aperta_il=ora)
        if pratica is not None:
            Pratica.objects.filter(id=pratica.id).update(richiede_revisione=True)
        eventi.scrivi("revisione.aperta", avvenuto_il=ora,
                      dati={"revisione_id": r.id, "tipo": tipo, "motivo": motivo,
                            "messaggio_id": messaggio.id if messaggio else None,
                            "ricevuta_id": ricevuta.id if ricevuta else None},
                      pratica_id=pratica.id if pratica else None, ente_id=pratica.ente_id if pratica else None,
                      campagna_id=campagna.id if campagna else None)
    return r


def chiudi(r: Revisione, decisione: str, *, attore: str, nota: str | None = None,
           ora: datetime | None = None) -> Revisione:
    """Chiude la revisione con la decisione della persona (o del sistema, se il motivo è venuto meno)."""
    ora = ora or datetime.now(timezone.utc)
    with transaction.atomic():
        r.refresh_from_db()
        if r.stato == "chiusa":
            raise NonDecidibile(f"revisione {r.id} già chiusa ({r.decisione})")
        testo = decisione if not nota else f"{decisione}: {nota}"[:500]
        Revisione.objects.filter(id=r.id).update(stato="chiusa", chiusa_il=ora, decisione=testo)
        p = r.pratica
        eventi.scrivi("revisione.chiusa", attore=attore, avvenuto_il=ora,
                      dati={"revisione_id": r.id, "tipo": r.tipo, "decisione": decisione,
                            **({"nota": nota[:500]} if nota else {})},
                      pratica_id=p.id if p else None, ente_id=p.ente_id if p else None,
                      campagna_id=r.campagna_id)
        if p is not None:
            aggiorna_flag(p)
        r.refresh_from_db()
    return r


def aggiorna_flag(p: Pratica) -> None:
    """``richiede_revisione`` acceso solo se la pratica ha revisioni aperte o messaggi da rivedere."""
    from aco.pratiche.models import MessaggioPec

    aperta = (Revisione.objects.filter(pratica=p).exclude(stato="chiusa").exists()
              or MessaggioPec.objects.filter(pratica=p, richiede_revisione=True).exists())
    Pratica.objects.filter(id=p.id).update(richiede_revisione=aperta)


def chiudi_per(*, tipo: str, decisione: str, attore: str, messaggio=None, pratica=None, ricevuta=None) -> int:
    """Chiude le revisioni aperte di ``tipo`` sull'oggetto indicato (es. dopo un'azione che le risolve)."""
    q = Revisione.objects.filter(tipo=tipo).exclude(stato="chiusa")
    if messaggio is not None:
        q = q.filter(messaggio=messaggio)
    if pratica is not None:
        q = q.filter(pratica=pratica)
    if ricevuta is not None:
        q = q.filter(ricevuta=ricevuta)
    n = 0
    for r in list(q):
        chiudi(r, decisione, attore=attore)
        n += 1
    return n
