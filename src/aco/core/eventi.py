# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scrittura e verifica della catena di eventi (01 EVT-R01, EVT-R02)."""
import hashlib
import json
from datetime import datetime, timezone

from django.db import transaction

from aco.core.models import Evento

HASH_ZERO = "0" * 64

# Elenco chiuso dei tipi (01 § 7), versionato: aggiungere, mai rinominare
VERSIONE_TIPI = 13  # 13: T27, T25, collegamenti confermati, documenti oscurati e pubblicati (#21); 12: scheda dei metadati di ogni file ricevuto (20 § 2bis, D-32); 11: estrazione dei campi dalle risposte (20); 10: pool di caselle e taratura (D-27); 9: categorie di richiesta e valutazione del ripiego (17); 8: modifica della campagna e bozza da API/MCP (#12); 7: garante sentito ed esportazione ZIP (#14); 6: webhook e ancora dell'audit (07 § 6, SEC-R15); 5: impostazioni dall'interfaccia web (M5); 2: tipi pec.* di M2; 3: firma e minimizzazione di M3; 4: campagne, API, LLM di M4
TIPI = frozenset({
    "pratica.creata", "pratica.stato_cambiato",
    "pec.inviata", "pec.accettata", "pec.consegnata", "pec.errore", "pec.anomalia",
    "risposta.ricevuta", "risposta.interpretata",
    "scadenza.creata", "scadenza.superata", "invio.rinviato",
    "campagna.prova_a_secco", "campagna.approvata", "campagna.sospesa",
    "campagna.ripresa", "campagna.completata",
    "segnalazione.proposta", "segnalazione.approvata", "segnalazione.inviata",
    "archivio.verificato", "casella.illeggibile", "ente.pec_cambiata",
    # M2, sottosistema PEC (02): aggiunti, mai rinominati
    "pec.ricevuta", "pec.casella_stato", "pec.limite_fornitore", "pec.prova_casella",
    "pec.uidvalidity_cambiato", "pec.non_collegato",
    # M3, pratica singola (03, 14, 02 PEC-R23b)
    "pratica.approvazione", "firma.confermata", "firma.revocata", "firma.apposta", "pdf.generato", "archivio.cancellato",
    # M4, campagne, API e interpretazione (04, 05, 07)
    "campagna.creata", "campagna.righe_caricate", "campagna.avviata", "campagna.annullata",
    "risposta.classificata", "revisione.aperta", "revisione.chiusa", "api.token_creato", "api.token_revocato",
    # M5, interfaccia web (08 § 8)
    "impostazione.cambiata",
    # M4, webhook e audit (07 API-R27, SEC-R15)
    "webhook.eliminato", "webhook.disattivato", "audit.ancora",
    # Residui di M3/M5 (#14): T22 senza cambio di stato, ZIP della pratica (10 DLP-R01)
    "pratica.garante_sentito", "pratica.esportata",
    # #12: PATCH della campagna (07 § 4.2), bozza di pratica da API o MCP (13 MCP-R18)
    "campagna.modificata", "pratica.bozza_creata",
    # 17: categorie di richiesta versionate, confronto con il ripiego
    "categoria.versione_creata", "ripiego.valutato",
    # D-27 (2/12/2026): pool di caselle di invio, taratura dei limiti
    "campagna.casella_esclusa", "pec.taratura",
    # 20 (7/12/2026): estrazione dei campi dalle risposte secondo lo schema della campagna
    "estrazione.completata",
    # D-32 (9/12/2026): scheda dei metadati di ogni file ricevuto, proposta dall'LLM o corretta da una persona
    "documento.descritto",
    # #21 (9/12/2026), lacune della demo: T27, T25, collegamenti confermati, pubblicazione dei documenti oscurati (15)
    "pratica.segnalazione_collegata", "pratica.notifica_ricorso_amministrazione", "pec.collegamento_confermato",
    "documento.oscurato", "documento.pubblicato", "documento.non_pubblicabile",
})


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None:  # l'hash non deve dipendere dal fuso della macchina
        raise ValueError("avvenuto_il senza fuso orario")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def calcola_hash(hash_prec: str, campi: dict) -> str:
    """hash = sha256(hash_prec || '\\n' || json canonico dei campi)."""
    canonico = json.dumps(campi, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(f"{hash_prec}\n{canonico}".encode("utf-8")).hexdigest()


def _campi(ev: Evento) -> dict:
    return {
        "id": ev.id, "avvenuto_il": _iso(ev.avvenuto_il), "tipo": ev.tipo,
        "pratica_id": ev.pratica_id, "campagna_id": ev.campagna_id, "ente_id": ev.ente_id,
        "attore": ev.attore, "dati": ev.dati, "blob_sha256": ev.blob_id,
        "pubblico": 1 if ev.pubblico else 0,
    }


def campi(ev: Evento) -> dict:
    """Campi coperti dall'hash, nel formato stabile usato anche fuori (es. ``eventi.jsonl`` dello ZIP)."""
    return _campi(ev)


def scrivi(tipo: str, *, attore: str = "sistema", dati: dict | None = None,
           pubblico: bool = False, **altri) -> Evento:
    """Aggiunge un evento in coda alla catena.

    Va chiamata dentro la transazione della modifica descritta (EVT-R02); con
    transaction_mode IMMEDIATE l'atomic esterno prende subito il lock di scrittura,
    così hash_prec e id si leggono senza corse fra web e worker.
    """
    if tipo not in TIPI:
        raise ValueError(f"tipo di evento sconosciuto: {tipo}")
    avvenuto = altri.pop("avvenuto_il", None) or datetime.now(timezone.utc)
    _iso(avvenuto)
    # Il JSON salvato e riletto deve dare lo stesso hash: si normalizza subito (tuple, Decimal...)
    dati = json.loads(json.dumps(dati or {}, default=str))
    with transaction.atomic():
        # Idempotenza (WF-R28): stessa (pratica, tipo, riferimento) -> evento già scritto
        if altri.get("pratica_id") is not None and altri.get("riferimento") is not None:
            esistente = Evento.objects.filter(pratica_id=altri["pratica_id"], tipo=tipo,
                                              riferimento=altri["riferimento"]).first()
            if esistente is not None:
                return esistente
        ultimo = Evento.objects.order_by("-id").values("id", "hash").first()
        ev = Evento(
            id=(ultimo["id"] + 1) if ultimo else 1,
            avvenuto_il=avvenuto, tipo=tipo, attore=attore, dati=dati, pubblico=pubblico,
            hash_prec=ultimo["hash"] if ultimo else HASH_ZERO, **altri,
        )
        ev.hash = calcola_hash(ev.hash_prec, _campi(ev))
        ev.save(force_insert=True)
    return ev


def verifica_catena() -> list[int]:
    """Ricalcola la catena; restituisce gli id degli eventi non validi (vuota = integra)."""
    errori, prec = [], HASH_ZERO
    for ev in Evento.objects.order_by("id").iterator():
        if ev.hash_prec != prec or ev.hash != calcola_hash(ev.hash_prec, _campi(ev)):
            errori.append(ev.id)
        prec = ev.hash
    return errori
