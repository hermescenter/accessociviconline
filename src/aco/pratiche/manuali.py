# SPDX-License-Identifier: AGPL-3.0-or-later
"""Azioni manuali sulla pratica che non nascono da una classificazione (03 § 5): T14 e T22.

Colla sopra ``transita`` e ``termini``: la CLI e la web chiamano queste, nessuna regola altrove.
"""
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
