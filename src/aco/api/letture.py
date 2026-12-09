# SPDX-License-Identifier: AGPL-3.0-or-later
"""Funzioni di sola lettura, le stesse per REST e MCP (13 MCP-R03, MCP-R20).

Pubbliche: solo campagne pubbliche e loro pratiche, senza dati del richiedente (07 API-R12: ciò che non è
visibile è «non trovato»). Private: nell'ambito dell'utente (titolare o proprietario della campagna).
Niente qui importa invio PEC, scheduler o approvazioni (MCP-R17).
"""
from datetime import datetime

from django.db.models import Q

from aco.core.models import Evento
from aco.enti.models import Ente
from aco.pratiche.models import Campagna, Interpretazione, MessaggioPec, Pratica, Revisione, Scadenza


class NonTrovato(Exception):
    pass


def _iso(x):
    return x.isoformat() if x else None


# ---------------------------------------------------------------- serializzazioni

def campagna(c: Campagna, *, privata: bool = False) -> dict:
    d = {"codice": c.codice, "titolo": c.titolo, "descrizione": c.descrizione, "pubblica": c.pubblica,
         "stato": c.stato, "limiti": c.limiti, "creata_il": _iso(c.creata_il), "approvata_il": _iso(c.approvata_il),
         "motivo_sospensione": c.motivo_sospensione, "pratiche": c.pratiche.count(),
         "categoria_richiesta": (f"{c.categoria_versione.categoria.codice}@{c.categoria_versione.versione}"
                                 if c.categoria_versione_id else None)}
    if privata:
        from aco.pec import pool

        d.update(ident_esterno=c.ident_esterno, casella=c.casella.indirizzo,
                 caselle_invio=[x.indirizzo for x in pool.caselle_invio(c)],
                 casella_ricezione=c.casella_ricezione.indirizzo if c.casella_ricezione_id else None,
                 righe={"ok": c.righe.filter(esito_validazione="ok").count(),
                        "scartate": c.righe.exclude(esito_validazione="ok").count()})
    return d


def ente(e: Ente) -> dict:
    return {"codice_ipa": e.codice_ipa, "denominazione": e.denominazione, "categoria": e.categoria_ipa,
            "regione": e.regione, "provincia": e.provincia, "pec": e.pec_istituzionale,
            "amministrazione_trasparente": e.url_amministrazione_trasparente, "cessato_il": _iso(e.cessato_il)}


def _scadenze(p: Pratica) -> list[dict]:
    return [{"tipo": s.tipo, "scade_il": _iso(s.scade_il), "stato": s.stato}
            for s in Scadenza.objects.filter(pratica=p).order_by("scade_il")]


def pratica_pubblica(p: Pratica) -> dict:
    """Pratica oscurata: niente richiedente, niente variabili personali, niente PDF (07 § 8.2, MCP-R22)."""
    return {"codice": p.codice, "campagna": p.campagna.codice if p.campagna_id else None,
            "ente": {"codice_ipa": p.ente.codice_ipa, "denominazione": p.ente.denominazione},
            "stato": p.stato, "esito": p.esito, "esito_parziale": p.esito_parziale,
            "creata_il": _iso(p.creata_il), "consegnata_il": _iso(p.data_consegna), "chiusa_il": _iso(p.chiusa_il),
            "scadenze": _scadenze(p)}


def pratica_assistente(p: Pratica) -> dict:
    """Vista per un assistente via MCP (MCP-R22): niente richiedente né variabili delle righe, che possono
    contenere nome, codice fiscale o indirizzo; restano solo i documenti chiesti."""
    d = pratica_privata(p)
    d["richiedente"] = {"id": p.richiedente_id}
    d["variabili"] = {k: v for k, v in d["variabili"].items() if k in ("documenti", "cig", "anno", "periodo")}
    d["righe_campagna"] = None
    return d


def messaggio_assistente(m: MessaggioPec) -> dict:
    """Come ``messaggio`` ma senza mittente e destinatario: uno dei due è la PEC del richiedente (MCP-R22)."""
    return {k: v for k, v in messaggio(m).items() if k not in ("da", "a")}


def _ripiego(p: Pratica) -> dict | None:
    """Ultimo confronto con il ripiego (17 § 6) ed esito di dettaglio («parziale_utile»)."""
    from aco.risposte import ripiego

    v = ripiego.ultima(p)
    if v is None:
        return None
    return {"decisione": v.decisione, "proposta": v.proposta, "voci": v.voci, "argomenti": v.argomenti,
            "esito_dettaglio": ripiego.esito_dettaglio(p), "valutata_il": _iso(v.creata_il)}


def pratica_privata(p: Pratica) -> dict:
    """Pratica completa per il titolare (REST privata). Per l'MCP: ``pratica_assistente``."""
    ultima = Interpretazione.objects.filter(messaggio__pratica=p).order_by("-id").first()
    return {**pratica_pubblica(p), "oggetto": p.oggetto, "tipo_accesso": p.tipo_accesso,
            "variabili": {k: v for k, v in (p.variabili or {}).items() if k != "righe"},
            "righe_campagna": (p.variabili or {}).get("righe"), "pec_destinatario": p.pec_destinatario,
            "richiedente": {"id": p.richiedente_id, "denominazione": p.richiedente.denominazione},
            "pdf_sha256": p.pdf_blob_id, "richiede_revisione": p.richiede_revisione,
            "segnalata_anac": p.segnalata_anac, "segnalazione_riferimento": p.segnalazione_riferimento,
            "ripiego": _ripiego(p),
            "interpretazione": None if ultima is None else {
                "tipo": ultima.tipo, "confidenza": ultima.confidenza, "applicata": ultima.applicata,
                "fonte": "umano" if ultima.autore_id else (ultima.chiamata.fornitore if ultima.chiamata else None),
                "motivi_diniego": ultima.dati.get("motivi_diniego"), "sintesi": ultima.dati.get("sintesi")}}


def messaggio(m: MessaggioPec) -> dict:
    return {"id": m.id, "direzione": m.direzione, "tipo": m.tipo, "oggetto": m.oggetto, "stato_pec": m.stato_pec,
            "da": m.da, "a": m.a, "inviato_il": _iso(m.inviato_il), "ricevuto_il": _iso(m.ricevuto_il),
            "eml_sha256": m.eml_blob_id,
            "ricevute": [{"tipo": r.tipo, "data_certificata": _iso(r.data_certificata), "errore": r.errore}
                         for r in m.ricevute.order_by("id")]}


def evento(e: Evento) -> dict:
    return {"id": e.id, "tipo": e.tipo, "avvenuto_il": _iso(e.avvenuto_il), "pratica_id": e.pratica_id,
            "campagna_id": e.campagna_id, "dati": e.dati, "hash": e.hash}


def revisione(r: Revisione) -> dict:
    return {"id": r.id, "tipo": r.tipo, "stato": r.stato, "motivo": r.motivo, "aperta_il": _iso(r.aperta_il),
            "pratica": r.pratica.codice if r.pratica_id else None, "messaggio_id": r.messaggio_id,
            "ricevuta_id": r.ricevuta_id, "campagna": r.campagna.codice if r.campagna_id else None}


# ---------------------------------------------------------------- pubbliche

def campagne_pubbliche():
    return Campagna.objects.filter(pubblica=True).exclude(stato__in=("bozza", "prova_a_secco")).order_by("-creata_il")


def campagna_pubblica(codice: str) -> Campagna:
    c = campagne_pubbliche().filter(codice=codice).first()
    if c is None:
        raise NonTrovato(codice)
    return c


def pratiche_pubbliche(codice_campagna: str, *, stato=None, esito=None, ente=None):
    q = Pratica.objects.filter(campagna=campagna_pubblica(codice_campagna)).select_related("ente", "campagna")
    if stato:
        q = q.filter(stato=stato)
    if esito:
        q = q.filter(esito=esito)
    if ente:
        q = q.filter(ente__codice_ipa=ente)
    return q.order_by("id")


def pratica_pubblica_per_codice(codice: str) -> Pratica:
    p = Pratica.objects.select_related("ente", "campagna").filter(
        codice=codice, campagna__pubblica=True).exclude(campagna__stato="bozza").first()
    if p is None:
        raise NonTrovato(codice)
    return p


def registro_pubblico(dopo: int = 0):
    """Eventi pubblici delle campagne pubbliche e ancore giornaliere dell'audit (07 SEC-R15)."""
    return Evento.objects.filter(
        Q(campagna_id__in=campagne_pubbliche().values("id"))
        | Q(tipo="audit.ancora", campagna_id__isnull=True, pratica_id__isnull=True),
        pubblico=True, id__gt=dopo).order_by("id")


def eventi_pubblici(codice_campagna: str, dopo: int = 0):
    c = campagna_pubblica(codice_campagna)
    return Evento.objects.filter(campagna_id=c.id, pubblico=True, id__gt=dopo).order_by("id")


def statistiche(codice_campagna: str, *, privata_utente=None) -> dict:
    c = campagna_privata(privata_utente, codice_campagna) if privata_utente else campagna_pubblica(codice_campagna)
    q = Pratica.objects.filter(campagna=c)
    per = lambda campo: {k: n for k, n in ((x[campo], x["n"]) for x in _conta(q, campo)) if k}  # noqa: E731
    return {"campagna": c.codice, "pratiche": q.count(), "per_stato": per("stato"), "per_esito": per("esito")}


def _conta(q, campo):
    from django.db.models import Count

    return q.values(campo).annotate(n=Count("id")).order_by(campo)


def ente_per_codice(codice_ipa: str) -> Ente:
    e = Ente.objects.filter(codice_ipa__iexact=codice_ipa).first()
    if e is None:
        raise NonTrovato(codice_ipa)
    return e


def cerca_enti(testo: str = "", *, categoria=None, regione=None):
    q = Ente.objects.filter(cessato_il__isnull=True)
    if testo:
        q = q.filter(Q(denominazione__icontains=testo) | Q(codice_ipa__iexact=testo))
    if categoria:
        q = q.filter(categoria_ipa__iexact=categoria)
    if regione:
        q = q.filter(regione__iexact=regione)
    return q.order_by("denominazione")


# ---------------------------------------------------------------- private (ambito dell'utente, 07 § 5.2)

def _ambito_pratiche(utente):
    return Pratica.objects.filter(Q(richiedente__utente=utente) | Q(campagna__creata_da=utente))


def campagne_private(utente):
    return Campagna.objects.filter(creata_da=utente).order_by("-creata_il")


def campagna_privata(utente, codice: str) -> Campagna:
    c = campagne_private(utente).filter(codice=codice).first()
    if c is None:
        raise NonTrovato(codice)
    return c


def pratiche_private(utente, *, campagna=None, stato=None, aggiornate_dopo: datetime | None = None):
    q = _ambito_pratiche(utente).select_related("ente", "campagna", "richiedente")
    if campagna:
        q = q.filter(campagna__codice=campagna)
    if stato:
        q = q.filter(stato=stato)
    if aggiornate_dopo:
        q = q.filter(id__in=Evento.objects.filter(avvenuto_il__gt=aggiornate_dopo, pratica_id__isnull=False)
                     .values("pratica_id"))
    return q.order_by("id")


def pratica_privata_per_codice(utente, codice: str) -> Pratica:
    p = _ambito_pratiche(utente).select_related("ente", "campagna", "richiedente").filter(codice=codice).first()
    if p is None:
        raise NonTrovato(codice)
    return p


def messaggi_pratica(utente, codice: str):
    return pratica_privata_per_codice(utente, codice).messaggi.order_by("id")


def eventi_privati(utente, dopo: int = 0):
    pratiche = _ambito_pratiche(utente).values("id")
    campagne = campagne_private(utente).values("id")
    return Evento.objects.filter(Q(pratica_id__in=pratiche) | Q(campagna_id__in=campagne), id__gt=dopo).order_by("id")


def revisioni(utente, tipo: str | None = None):
    # posta non collegata e ricevute orfane non hanno pratica: le vede il titolare della casella che le ha ricevute
    q = Revisione.objects.exclude(stato="chiusa").filter(
        Q(pratica__in=_ambito_pratiche(utente)) | Q(campagna__creata_da=utente)
        | Q(pratica__isnull=True, messaggio__casella__richiedente__utente=utente)
        | Q(pratica__isnull=True, ricevuta__casella__richiedente__utente=utente)).select_related("pratica", "campagna")
    if tipo:
        q = q.filter(tipo=tipo)
    return q.order_by("aperta_il")


# ---------------------------------------------------------------- categorie di richiesta (17), sola lettura

def categorie() -> list[dict]:
    from aco.campagne import categorie as C

    return C.elenco()


def categoria(codice: str, versione: int | None = None) -> dict:
    """Documento ``aco.categoria-richiesta/1``; NonTrovato se manca (anche per MCP, che non importa le campagne)."""
    from aco.campagne import categorie as C

    try:
        return C.documento(C.trova(f"{codice}@{versione}" if versione else codice))
    except C.CategoriaNonValida as e:
        raise NonTrovato(codice) from e
