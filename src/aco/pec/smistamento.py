# SPDX-License-Identifier: AGPL-3.0-or-later
"""Decisioni umane sulla posta che la lettura non ha collegato con certezza (01 PEC-R04, PEC-R05; 02 PEC-R52).

- ``collega``: conferma un collegamento debole (mittente = PEC di una sola pratica aperta) o collega a una pratica
  un messaggio arrivato senza riferimenti; poi la pratica avanza come per un collegamento forte (T10 o T31);
- ``estraneo``: il messaggio non riguarda nessuna pratica (newsletter, PEC di terzi);
- ``ricevuta``: decisione su una ricevuta orfana (estranea, o collegata a un messaggio inviato con quel Message-ID).

Colla sopra ``revisioni``, ``ricezione`` e ``transizioni``: web, CLI e demo chiamano queste.
"""
from django.db import transaction

from aco.core import eventi
from aco.pratiche import revisioni
from aco.pratiche.models import MessaggioPec, Pratica, Revisione, RicevutaPec


class NonCollegabile(Exception):
    pass


def _pratica_del_richiedente(m: MessaggioPec, codice: str) -> Pratica:
    p = Pratica.objects.filter(codice=codice, richiedente_id=m.casella.richiedente_id).first()
    if p is None:
        raise NonCollegabile(f"pratica {codice} non trovata fra quelle del titolare della casella")
    if p.stato in ("bozza", "approvata", "annullata"):
        raise NonCollegabile(f"{codice}: pratica {p.stato}, nessuna risposta possibile")
    return p


def collega(m: MessaggioPec, *, attore: str, codice: str | None = None, nota: str | None = None) -> Pratica:
    """Conferma il collegamento (debole) del messaggio o lo collega alla pratica ``codice``; poi T10/T31."""
    from aco.pec import ricezione

    with transaction.atomic():
        m.refresh_from_db()
        if m.direzione != "entrata":
            raise NonCollegabile("solo i messaggi ricevuti si collegano")
        prima = m.pratica_id
        if codice:
            p = _pratica_del_richiedente(m, codice)
        elif m.pratica_id:
            p = m.pratica
        else:
            raise NonCollegabile("indica la pratica a cui collegare il messaggio")
        if m.tipo == "non_riconosciuto":
            m.tipo = "risposta_ente"
        m.pratica, m.richiede_revisione = p, False
        m.save(update_fields=["pratica", "richiede_revisione", "tipo"])
        eventi.scrivi("pec.collegamento_confermato", attore=attore,
                      dati={"messaggio_id": m.id, "da_pratica_id": prima, "a": p.codice,
                            "livello": "debole_confermato" if prima == p.id else "manuale",
                            **({"nota": nota[:500]} if nota else {})},
                      pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id)
        for r in Revisione.objects.filter(messaggio=m, tipo="messaggio_non_collegato").exclude(stato="chiusa"):
            if r.pratica_id != p.id:  # la revisione segue la pratica scelta
                Revisione.objects.filter(id=r.id).update(pratica=p, campagna=p.campagna)
            revisioni.chiudi(r, f"collegato a {p.codice}", attore=attore, nota=nota)
        if prima and prima != p.id:
            revisioni.aggiorna_flag(Pratica.objects.get(id=prima))
        if m.tipo == "risposta_ente":
            if prima != p.id:  # con il collegamento debole l'evento c'è già (ricezione._entrata)
                eventi.scrivi("risposta.ricevuta", attore=attore,
                              dati={"messaggio_id": m.id, "tipo": m.tipo, "correlazione": "manuale"},
                              pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id,
                              pubblico=bool(p.campagna_id and p.campagna.pubblica))
            ricezione.avanza(p)
        revisioni.aggiorna_flag(p)
    p.refresh_from_db()
    return p


def estraneo(m: MessaggioPec, *, attore: str, nota: str | None = None) -> int:
    """Il messaggio non riguarda nessuna pratica: chiude le sue revisioni di smistamento."""
    with transaction.atomic():
        if m.pratica_id:
            MessaggioPec.objects.filter(id=m.id).update(pratica=None, richiede_revisione=False)
            p = m.pratica
        else:
            MessaggioPec.objects.filter(id=m.id).update(richiede_revisione=False)
            p = None
        n = 0
        for r in Revisione.objects.filter(messaggio=m, tipo="messaggio_non_collegato").exclude(stato="chiusa"):
            revisioni.chiudi(r, "estraneo", attore=attore, nota=nota)
            n += 1
        if p is not None:
            revisioni.aggiorna_flag(p)
    return n


def ricevuta(r: Revisione, decisione: str, *, attore: str, message_id: str | None = None,
             nota: str | None = None) -> Revisione:
    """Ricevuta orfana: ``estranea`` (non riguarda ACO) o ``collega`` al messaggio inviato con ``message_id``
    (solo il riferimento: gli effetti di stato non si ricalcolano, li decide la persona sulla pratica)."""
    if r.tipo != "ricevuta_orfana" or r.ricevuta_id is None:
        raise NonCollegabile("non è la revisione di una ricevuta orfana")
    if decisione == "estranea":
        return revisioni.chiudi(r, "estranea", attore=attore, nota=nota)
    if decisione != "collega" or not message_id:
        raise NonCollegabile("decisione: estranea, oppure collega con il Message-ID del messaggio inviato")
    ric = RicevutaPec.objects.get(id=r.ricevuta_id)
    mid = message_id.strip()
    if not mid.startswith("<"):
        mid = f"<{mid}>"
    m = MessaggioPec.objects.filter(direzione="uscita", message_id=mid,
                                    casella__richiedente_id=ric.casella.richiedente_id).first()
    if m is None:
        raise NonCollegabile(f"nessun messaggio inviato con Message-ID {mid}")
    with transaction.atomic():
        RicevutaPec.objects.filter(id=ric.id).update(messaggio=m)
        Revisione.objects.filter(id=r.id).update(pratica=m.pratica, campagna=m.pratica.campagna if m.pratica else None)
        p = m.pratica
        eventi.scrivi("pec.collegamento_confermato", attore=attore,
                      dati={"ricevuta_id": ric.id, "messaggio_id": m.id, "livello": "ricevuta_manuale"},
                      pratica_id=p.id if p else None, ente_id=p.ente_id if p else None,
                      campagna_id=p.campagna_id if p else None)
        return revisioni.chiudi(r, f"collegata al messaggio {m.id}", attore=attore, nota=nota)
