# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pool di caselle di invio e casella di ricezione (decisione di Fabio del 2/12/2026, D-27; 02 PEC-R03f, PEC-R06b;
04 CAM-R03b, CAM-R03c, SCH-R43).

- Una campagna invia da più caselle: la principale (``campagna.casella``) più quelle di ``campagna_casella``.
- Ogni nuova richiesta va alla casella con la **capacità residua** di oggi più alta (round-robin pesato sulla
  capacità); da lì in poi la pratica resta legata a quella casella (``pratica.casella``).
- Solleciti, riesami e istanze al titolare del potere sostitutivo partono dalla stessa casella della richiesta se è
  attiva (parametro d'istanza ``seguiti_stessa_casella``, default 1), altrimenti da un'altra casella del pool.
- Il domicilio digitale per le risposte (``Reply-To`` e testo dell'istanza) è la casella di ricezione: quella della
  campagna, altrimenti quella dell'istanza (parametro ``casella_ricezione``), altrimenti la casella di invio.
- Una casella sospesa esce dal pool con un avviso; se non resta nessuna casella di invio la campagna si sospende.

Il limite per ente non cambia: lo slot (01 LIM-R01) è per ente, qualunque sia la casella.
"""
import logging
from datetime import datetime

from django.db.models import Q

from aco.core.models import ParametroIstanza
from aco.pec.finestra import ROMA, giorno_roma, ore

log = logging.getLogger(__name__)
SENZA_LIMITE = 500  # SCH-R42: capacità di una casella senza alcun limite (la rampa massima)


def _parametro(nome: str, default: int) -> int:
    p = ParametroIstanza.objects.filter(nome=nome).first()
    return default if p is None else p.valore


# ---------------------------------------------------------------- ricezione

def casella_ricezione_istanza(richiedente_id: int):
    """Parametro d'istanza ``casella_ricezione`` (id; 0 = nessuna), solo se è del richiedente e riceve."""
    from aco.pratiche.models import CasellaPec

    cid = _parametro("casella_ricezione", 0)
    if not cid:
        return None
    return CasellaPec.objects.filter(id=cid, richiedente_id=richiedente_id).exclude(ruolo="invio").first()


def casella_ricezione(pratica):
    """Domicilio digitale per le risposte della pratica (CAM-R03c)."""
    c = pratica.campagna if pratica.campagna_id else None
    if c is not None and c.casella_ricezione_id:
        return c.casella_ricezione
    return casella_ricezione_istanza(pratica.richiedente_id) or pratica.casella


# ---------------------------------------------------------------- pool di invio

def caselle_invio(campagna) -> list:
    """Caselle di invio della campagna: la principale e poi le altre del pool, in ordine di aggiunta."""
    altre = [r.casella for r in campagna.pool.select_related("casella").order_by("id")]
    return [campagna.casella, *[x for x in altre if x.id != campagna.casella_id]]


def capacita(casella, finestra=None) -> int:
    """SCH-R42: min(max_per_giorno, max_per_ora × ore della finestra, max_per_minuto × minuti); NULL non conta."""
    h = ore(finestra)
    v = [x for x in (casella.max_per_giorno, casella.max_per_ora and casella.max_per_ora * h,
                     casella.max_per_minuto and casella.max_per_minuto * h * 60) if x]
    return min(v) if v else SENZA_LIMITE


def usati_oggi(casella, ora: datetime) -> int:
    """Messaggi della casella partiti oggi (Europe/Rome) più quelli in coda non ancora partiti."""
    from aco.pratiche.models import MessaggioPec

    inizio = datetime.combine(giorno_roma(ora), datetime.min.time(), tzinfo=ROMA)
    base = MessaggioPec.objects.filter(casella=casella, direzione="uscita")
    return base.filter(Q(smtp_iniziato_il__gte=inizio) | Q(stato_pec="in_coda", smtp_iniziato_il__isnull=True)).count()


def residuo(casella, ora: datetime, finestra=None) -> int:
    return max(0, capacita(casella, finestra) - usati_oggi(casella, ora))


def disponibile(casella, ora: datetime) -> bool:
    """Può ricevere nuovi invii adesso: casella di invio, attiva, non in pausa (PEC-R18c)."""
    return casella.invia and casella.stato == "attiva" and not (casella.pausa_fino_a and casella.pausa_fino_a > ora)


def scegli(caselle, ora: datetime, finestra=None, preferita=None):
    """Round-robin pesato sulla capacità: fra le caselle disponibili con residuo, quella con la quota di capacità
    di oggi ancora libera più alta (residuo / capacità; a parità, la prima dell'elenco). Così due caselle da 150 e
    una da 300 ricevono 1/4, 1/4 e 1/2 delle richieste. ``preferita`` vince se è disponibile e ha residuo.
    None se nessuna può inviare."""
    if preferita is not None and disponibile(preferita, ora) and residuo(preferita, ora, finestra) > 0:
        return preferita
    migliore, best = None, 0.0
    for c in caselle:
        if not disponibile(c, ora):
            continue
        cap = capacita(c, finestra)
        quota = max(0, cap - usati_oggi(c, ora)) / cap
        if quota > best:
            migliore, best = c, quota
    return migliore


def capacita_pool(campagna, finestra=None) -> int:
    """Capacità giornaliera delle caselle di invio non sospese della campagna (SCH-R42 sul pool)."""
    return sum(capacita(c, finestra) for c in caselle_invio(campagna) if c.invia and c.stato == "attiva")


def casella_seguito(pratica, ora: datetime):
    """CAM-R03b: casella da cui parte un seguito. La stessa della richiesta se attiva (``seguiti_stessa_casella``
    = 1, default); altrimenti la casella del pool con più residuo; in mancanza, quella della pratica (resta in coda)."""
    stessa = _parametro("seguiti_stessa_casella", 1)
    propria = pratica.casella
    if pratica.campagna_id is None:
        return propria
    pool = caselle_invio(pratica.campagna)
    if stessa and propria.invia and propria.stato == "attiva":
        return propria
    return scegli(pool, ora, preferita=propria if stessa else None) or propria


# ---------------------------------------------------------------- sospensione di una casella (SCH-R43)

def casella_sospesa(casella, motivo: str | None, *, ora: datetime | None = None) -> list[dict]:
    """Avviso e ridistribuzione quando una casella va in ``sospesa``: per ogni campagna in invio che la usa, evento
    ``campagna.casella_esclusa`` (registro, poi notifica personale) e, se non resta nessuna casella di invio
    attiva, sospensione della campagna. Le richieste già in coda su quella casella (al massimo un giro) restano lì:
    il messaggio è già composto con quel mittente."""
    from aco.campagne import servizi as S
    from aco.pratiche.models import Campagna, MessaggioPec

    ora = ora or datetime.now(tz=ROMA)
    esiti = []
    usata = Campagna.objects.filter(stato="in_invio").filter(
        Q(casella=casella) | Q(pool__casella=casella) | Q(casella_ricezione=casella)).distinct()
    in_coda = MessaggioPec.objects.filter(casella=casella, direzione="uscita", stato_pec="in_coda").count()
    for c in usata:
        rimaste = [x.indirizzo for x in caselle_invio(c) if x.id != casella.id and x.invia and x.stato == "attiva"]
        ruoli = [r for r, si in (("invio", any(x.id == casella.id for x in caselle_invio(c))),
                                 ("ricezione", c.casella_ricezione_id == casella.id)) if si]
        dati = {"casella": casella.indirizzo, "motivo": motivo, "ruoli": ruoli, "caselle_rimaste": rimaste,
                "messaggi_in_coda_sulla_casella": in_coda,
                "avviso": ("la casella di ricezione è sospesa: le risposte degli enti non si leggono finché non torna "
                           "attiva" if "ricezione" in ruoli else "nuovi invii ridistribuiti sulle altre caselle")}
        S._ev("campagna.casella_esclusa", c, dati=dati)
        log.warning("campagna %s: casella %s sospesa (%s), rimaste %s", c.codice, casella.indirizzo, motivo, rimaste)
        if "invio" in ruoli and not rimaste:
            S.sospendi(c, f"nessuna casella di invio attiva ({casella.indirizzo}: {motivo})", attore="sistema",
                       cifre={"casella": casella.indirizzo})
            dati["campagna_sospesa"] = True
        esiti.append({"campagna": c.codice, **dati})
    return esiti


def riepilogo(campagna, ora: datetime, finestra=None) -> list[dict]:
    """Stato del pool per web, CLI e API."""
    return [{"casella": c.indirizzo, "id": c.id, "ruolo": c.ruolo, "stato": c.stato,
             "in_pausa_fino_a": c.pausa_fino_a.isoformat() if c.pausa_fino_a and c.pausa_fino_a > ora else None,
             "capacita_giorno": capacita(c, finestra), "residuo_oggi": residuo(c, ora, finestra)}
            for c in caselle_invio(campagna)]

