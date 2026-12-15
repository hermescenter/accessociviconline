# SPDX-License-Identifier: AGPL-3.0-or-later
"""Le due scritture comuni a REST e MCP (13 MCP-R03, MCP-R18, MCP-R20): prova a secco e bozza di pratica.

Nessuna delle due invia, approva o prenota uno slot: la prova scrive solo il proprio rapporto, la bozza resta
ferma finché una persona non la approva dalla web o dalla CLI. Qui non si importano approvazione, avvio,
scheduler né invio PEC; ``campagne.servizi`` e ``pratiche.pdf`` si caricano solo dentro le funzioni.
"""
import uuid

from django.conf import settings
from django.db import transaction

from aco.api import letture as L
from aco.core import eventi
from aco.core.models import Evento


class NonAmmessa(Exception):
    """Richiesta valida ma non eseguibile (409 in REST, «errore» in MCP)."""


def prova(utente, codice: str, *, attore: str) -> dict:
    """Prova a secco di una campagna propria (04 CAM-R10..R12): calendario previsto, nessun invio."""
    from aco.campagne import servizi as S

    c = L.campagna_privata(utente, codice)
    try:
        r = S.prova_a_secco(c, attore=attore)
    except S.CampagnaNonAmmessa as e:
        raise NonAmmessa(str(e)) from e
    return {k: v for k, v in r.items() if k != "pratiche"} | {"esempi": r["pratiche"][:5]}


def url_pratica(codice: str) -> str:
    base = (settings.CONF.url_pubblico or f"http://{settings.CONF.host}:{settings.CONF.porta}").rstrip("/")
    return f"{base}/io/pratiche/{codice}/"


def _risposta(p, data: str) -> dict:
    r = {"codice": p.codice, "stato": p.stato, "data_prevista": data, "url_approvazione": url_pratica(p.codice)}
    if p.tipo_accesso == "generalizzato":  # 17 CAT-R25: le tre causali di rigetto, con gli avvisi da rivedere
        from aco.pratiche import ragionevolezza

        r["verifiche"] = ragionevolezza.dell_istanza(p.variabili)
    return r


def crea_bozza(utente, *, codice_ipa: str, documenti: list[str], tipo: str = "generalizzato",
               richiedente: int | None = None, casella: str | None = None, periodo: str | None = None,
               finalita: str | None = None, chiave_idempotenza: str | None = None, origine: str,
               cig: list[str] | None = None,
               attore: str) -> dict:
    """Pratica singola in ``bozza`` (03; 13 MCP-R18): come «nuova pratica» della web, senza anteprima,
    approvazione né invio. ``data_prevista`` è calcolata e non riservata (MCP-R20c). Con
    ``chiave_idempotenza`` (UUID) la stessa richiesta restituisce la stessa bozza."""
    from aco.campagne import servizi as S
    from aco.enti.models import Ente
    from aco.pratiche import pdf as pdf_mod
    from aco.pratiche.models import CasellaPec, Pratica, Richiedente
    from aco.pratiche.servizi import crea_pratica

    tipi = {"generalizzato": "richiesta_generalizzato", "semplice": "richiesta_semplice"}
    if tipo not in tipi:
        raise ValueError("tipo: generalizzato o semplice")
    documenti = [d.strip() for d in documenti or [] if d and d.strip()]
    if not 1 <= len(documenti) <= S.MAX_DOCUMENTI:
        raise ValueError(f"da 1 a {S.MAX_DOCUMENTI} documenti, intesi come tipi di documento (CAM-R04)")
    cig = list(dict.fromkeys(str(x).strip() for x in cig or [] if x and str(x).strip()))
    if len(cig) > S.MAX_CIG:
        raise ValueError(f"al massimo {S.MAX_CIG} CIG dello stesso ente (CAM-R04b)")
    if chiave_idempotenza is not None:
        try:
            chiave_idempotenza = str(uuid.UUID(str(chiave_idempotenza)))
        except ValueError as e:
            raise ValueError("chiave_idempotenza deve essere un UUID") from e
    ente = Ente.objects.filter(codice_ipa__iexact=codice_ipa, cessato_il__isnull=True).first()
    if ente is None:
        raise L.NonTrovato(codice_ipa)
    if not ente.pec_istituzionale:
        raise NonAmmessa(f"{ente.codice_ipa}: nessuna PEC in IndicePA; la pratica si crea dalla web indicandola")
    rich = Richiedente.objects.filter(utente=utente, **({"id": richiedente} if richiedente else {})).order_by("id").first()
    if rich is None:
        raise NonAmmessa("richiedente non trovato fra i propri")
    cas = CasellaPec.objects.filter(richiedente=rich).order_by("id")
    if casella:
        cas = cas.filter(indirizzo__iexact=casella) if "@" in casella else cas.filter(id=int(casella)) \
            if str(casella).isdigit() else cas.none()
    cas = cas.first()
    if cas is None:
        raise NonAmmessa("casella PEC non trovata fra quelle del richiedente")
    with transaction.atomic():  # IMMEDIATE: due chiamate con la stessa chiave non creano due bozze
        if chiave_idempotenza:
            ev = Evento.objects.filter(tipo="pratica.bozza_creata", dati__chiave_idempotenza=chiave_idempotenza,
                                       utente=utente).first()
            if ev is not None:
                p = Pratica.objects.get(id=ev.pratica_id)
                return _risposta(p, ev.dati.get("data_prevista"))
        tv = pdf_mod.template_versione(tipi[tipo])
        p = crea_pratica(ente=ente, richiedente=rich, casella=cas, template_versione=tv, tipo_accesso=tipo,
                         oggetto=f"Richiesta di accesso civico {tipo}",
                         variabili={"documenti": documenti, "periodo": periodo, "finalita": finalita, "ufficio": "",
                                    **({"cig": cig, "contratti": [{"cig": x} for x in cig],
                                        "riferimento": "CIG " + ", ".join(cig)} if cig else {})},
                         pec_destinatario=ente.pec_istituzionale, motivo_instradamento="pec IndicePA",
                         attore=attore)
        data = S.data_prevista_ente(ente)
        eventi.scrivi("pratica.bozza_creata", attore=attore, utente=utente,
                      dati={"origine": origine, "chiave_idempotenza": chiave_idempotenza, "data_prevista": data},
                      pratica_id=p.id, ente_id=ente.id)
    return _risposta(p, data)
