# SPDX-License-Identifier: AGPL-3.0-or-later
"""Creazione della pratica con codice stabile (01 § 1) ed evento ``pratica.creata``."""
import secrets

from django.db import IntegrityError, transaction
from django.utils import timezone

from aco.core import eventi
from aco.pratiche.models import Pratica

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def nuovo_codice(anno: int) -> str:
    return f"ACO-{anno}-" + "".join(secrets.choice(CROCKFORD) for _ in range(6))


def crea_pratica(*, attore: str = "sistema", **campi) -> Pratica:
    """INSERT in stato bozza; se il codice esiste già si rigenera (massimo 5 tentativi)."""
    campi.setdefault("creata_il", timezone.now())
    for _ in range(5):
        try:
            with transaction.atomic():
                p = Pratica.objects.create(codice=nuovo_codice(campi["creata_il"].year), **campi)
                c = p.campagna
                eventi.scrivi("pratica.creata", attore=attore,
                              dati={"codice": p.codice, "ente": p.ente.codice_ipa},
                              pratica_id=p.id, campagna_id=p.campagna_id, ente_id=p.ente_id,
                              pubblico=bool(c and c.pubblica))
                return p
        except IntegrityError as e:
            if "pratica.codice" not in str(e):
                raise
    raise RuntimeError("codice pratica: 5 collisioni di seguito")
