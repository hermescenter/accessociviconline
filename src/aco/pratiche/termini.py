# SPDX-License-Identifier: AGPL-3.0-or-later
"""Calcolo dei termini (03 § 6) e controllo periodico delle scadenze (WF-R28).

Calendario: ``holidays.Italy()`` più le domeniche (WF-R22); patroni esclusi, sabato
configurabile. Le funzioni di calcolo sono pure; ``alla_consegna``, ``sospendi`` e
``controlla`` scrivono righe ``scadenza`` ed eventi.
"""
import logging
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import holidays
from django.conf import settings
from django.db import transaction

from aco.core import eventi
from aco.pratiche import transizioni as tr
from aco.pratiche.models import Pratica, Revisione, Scadenza

log = logging.getLogger(__name__)
ROMA = ZoneInfo("Europe/Rome")

# Durate in giorni di calendario (03 § 6.1); parametri, non costanti di legge
GIORNI = {"risposta_ente": 30, "sollecito": 25, "riesame_rpct": 20, "potere_sostitutivo": 15,
          "ricorso_tar": 30}
GARANTE = 10                 # T22
MAX_SOSPENSIONE = 10         # WF-R24, art. 5 c. 5
MARGINE_CONSEGNA = 5         # WF-R24 [S] stima nostra senza base normativa
CHI = {"risposta_ente": "ente", "sollecito": "sistema", "riesame_rpct": "rpct", "potere_sostitutivo": "ente",
       "ricorso_tar": "utente", "difensore_civico": "ente"}  # S_dc (il difensore) e S_conf (l'ente), T25/T26
GIORNI_FERMA = 60            # WF-R53: pratica ferma in attesa di una decisione della persona


@lru_cache(maxsize=32)
def _festivi(anno: int):
    return holidays.Italy(years=anno)


def festivo_ente(d: date, sabato: bool | None = None) -> bool:
    if sabato is None:
        sabato = settings.CONF.termini_sabato_festivo
    return d.weekday() == 6 or (sabato and d.weekday() == 5) or d in _festivi(d.year)


def slitta(d: date, sabato: bool | None = None) -> date:
    """WF-R22: domenica o festività nazionale -> primo giorno utile successivo."""
    while festivo_ente(d, sabato):
        d += timedelta(days=1)
    return d


def giorno(dt: datetime | date) -> date:
    """WF-R21 e caso limite 9: il giorno si estrae in Europe/Rome."""
    return dt.astimezone(ROMA).date() if isinstance(dt, datetime) else dt


def scadenza(inizio: datetime | date, giorni: int, *, sposta: bool = True, sabato: bool | None = None) -> date:
    """WF-R20/R21: giorno iniziale escluso, giorni di calendario, slittamento solo per l'ente."""
    d = giorno(inizio) + timedelta(days=giorni)
    return slitta(d, sabato) if sposta else d


def anticipa_feriale(d: date) -> date:
    """Ssoll (03 § 6.1, 04 SCH-R05): fuori dai giorni di invio (lun-ven) si anticipa."""
    while d.weekday() >= 5 or d in _festivi(d.year):
        d -= timedelta(days=1)
    return d


def valida_sospensione(inizio: date | None, fine: date | None) -> None:
    """T13/T14: la fine della sospensione non precede l'inizio (ValueError, per web, CLI e servizi)."""
    if inizio and fine and fine < inizio:
        raise ValueError(f"la fine della sospensione ({fine.isoformat()}) precede l'inizio ({inizio.isoformat()})")


def con_sospensione(s1_originale: date, inizio: date, fine: date | None) -> tuple[date, int, bool]:
    """WF-R24: S1 = S1 senza slittamento + giorni di sospensione, poi WF-R22. (data, giorni, stima)."""
    valida_sospensione(inizio, fine)
    stima = fine is None
    if stima:
        fine = inizio + timedelta(days=MAX_SOSPENSIONE + MARGINE_CONSEGNA)
    giorni = (fine - inizio).days
    return slitta(s1_originale + timedelta(days=giorni)), giorni, stima


# ---------------------------------------------------------------- scritture

def _crea(pratica, tipo, inizio: date, giorni: int, *, regola: str, scade_il: date | None = None,
          stima=False, sospensione=0) -> Scadenza:
    scade_il = scade_il or scadenza(inizio, giorni, sposta=tipo != "ricorso_tar")
    s = Scadenza.objects.create(pratica=pratica, tipo=tipo, chi_agisce=CHI[tipo], data_inizio=inizio,
                                giorni=giorni, giorni_sospensione=sospensione, scade_il=scade_il,
                                regola=regola, stima=stima)
    eventi.scrivi("scadenza.creata", dati={"tipo": tipo, "scade_il": scade_il.isoformat(), "regola": regola,
                                           "stima": stima, "versione_holidays": holidays.__version__},
                  pratica_id=pratica.id, ente_id=pratica.ente_id, campagna_id=pratica.campagna_id,
                  riferimento=f"{tipo}@{scade_il.isoformat()}")
    return s


def _sostituisci(pratica, tipi):
    Scadenza.objects.filter(pratica=pratica, tipo__in=tipi, stato="aperta").update(stato="sostituita")


def sollecito_abilitato(pratica) -> bool:
    """WF-R05: default sì al giorno 25; una campagna può spegnerlo con limiti.sollecito = false."""
    c = pratica.campagna
    return not (c and (c.limiti or {}).get("sollecito") is False)


def alla_consegna(pratica, consegna: datetime):
    """T05/T32/T16: G0 = data certificata; S1 e Ssoll (le precedenti diventano «sostituita»)."""
    g0 = giorno(consegna)
    with transaction.atomic():
        _sostituisci(pratica, ("risposta_ente", "sollecito"))
        _crea(pratica, "risposta_ente", g0, GIORNI["risposta_ente"], regola="G0+30, WF-R22")
        if sollecito_abilitato(pratica):
            soll = anticipa_feriale(g0 + timedelta(days=GIORNI["sollecito"]))
            _crea(pratica, "sollecito", g0, GIORNI["sollecito"], regola="G0+25, anticipato al feriale",
                  scade_il=soll)


def al_seguito_consegnato(pratica, tipo: str, consegna: datetime):
    """T21 (riesame: S2) e PS1 (potere sostitutivo: S_ps)."""
    tipo_s = {"riesame": "riesame_rpct", "istanza_potere_sostitutivo": "potere_sostitutivo"}[tipo]
    with transaction.atomic():
        _sostituisci(pratica, (tipo_s,))
        _crea(pratica, tipo_s, giorno(consegna), GIORNI[tipo_s], regola=f"G0+{GIORNI[tipo_s]}, WF-R22")


def sospendi(pratica, inizio: date, fine: date | None = None):
    """T13/T14 con WF-R24: ricalcola S1 dalla S1 originale (senza slittamento).

    Alla ripresa (T14) si richiama con la ``fine`` vera: la riga stimata viene sostituita.
    Il sollecito non ancora partito si sposta a 5 giorni prima della nuova S1 (proposta,
    da confermare da Fabio). Senza S1 aperta (pratica mai consegnata) non fa nulla.
    """
    from aco.pratiche import seguiti

    s1 = Scadenza.objects.filter(pratica=pratica, tipo="risposta_ente", stato="aperta").order_by("-id").first()
    if s1 is None:
        return None
    originale = s1.data_inizio + timedelta(days=s1.giorni)
    nuova, giorni, stima = con_sospensione(originale, inizio, fine)
    with transaction.atomic():
        s1.stato = "sostituita"
        s1.save(update_fields=["stato"])
        n = _crea(pratica, "risposta_ente", s1.data_inizio, s1.giorni, regola="G0+30+sospensione, WF-R24",
                  scade_il=nuova, stima=stima, sospensione=giorni)
        Scadenza.objects.filter(id=s1.id).update(sostituita_da=n)
        if sollecito_abilitato(pratica) and not seguiti.sollecito_inviato(pratica):
            _sostituisci(pratica, ("sollecito",))
            anticipo = GIORNI["risposta_ente"] - GIORNI["sollecito"]
            _crea(pratica, "sollecito", s1.data_inizio, GIORNI["sollecito"] + giorni,
                  regola="S1 sospesa - 5, anticipato al feriale",
                  scade_il=anticipa_feriale(nuova - timedelta(days=anticipo)))
    return n


def _inizio_sospensione(pratica) -> date | None:
    from aco.core.models import Evento

    ev = (Evento.objects.filter(pratica_id=pratica.id, tipo="pratica.stato_cambiato",
                                dati__a="sospesa_controinteressati").order_by("-id").first())
    v = ev and ev.dati.get("sospensione_inizio")
    return date.fromisoformat(v) if v else None


def alla_transizione(pratica, da: str, a: str, dettagli: dict):
    """Chiamata da ``transita`` dentro la sua transazione: T13 sospende, T14 ricalcola con la fine vera."""
    fine = dettagli.get("sospensione_fine")
    fine = date.fromisoformat(fine) if fine else None
    if a == "sospesa_controinteressati":
        sospendi(pratica, date.fromisoformat(dettagli["sospensione_inizio"]), fine)
    elif da == "sospesa_controinteressati" and a == "in_attesa_risposta":
        inizio = _inizio_sospensione(pratica)
        if inizio:
            sospendi(pratica, inizio, fine or giorno(datetime.now(timezone.utc)))


def _promemoria_tar(pratica, da: date):
    _sostituisci(pratica, ("ricorso_tar",))
    _crea(pratica, "ricorso_tar", da, GIORNI["ricorso_tar"], regola="S+30, data prudente (WF-R23)")


def _superata(s: Scadenza, nuovo_stato: str | None, causa: str, **campi):
    """Evento idempotente (WF-R28, CA-05): uno per scadenza, con riferimento tipo@data."""
    p = s.pratica
    with transaction.atomic():
        eventi.scrivi("scadenza.superata", dati={"tipo": s.tipo, "scade_il": s.scade_il.isoformat()},
                      pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id,
                      riferimento=f"{s.tipo}@{s.scade_il.isoformat()}")
        Scadenza.objects.filter(id=s.id).update(stato="superata")
        if nuovo_stato:
            tr.transita(p, nuovo_stato, causa, **campi)


def controlla(ora: datetime | None = None) -> dict:
    """Job ogni 15 minuti (WF-R28); al primo avvio elabora una volta le scadenze arretrate (WF-R62)."""
    from aco.pratiche import seguiti

    ora = ora or datetime.now(timezone.utc)
    oggi = giorno(ora)
    conta = {"solleciti": 0, "s1": 0, "s2": 0, "s_ps": 0, "errori": 0}
    aperte = Scadenza.objects.select_related("pratica").filter(stato="aperta").order_by("scade_il", "id")
    for s in aperte.filter(tipo="sollecito", scade_il__lte=oggi):
        p = s.pratica
        if p.stato in ("sospesa_controinteressati", "da_classificare"):
            continue  # resta aperta: alla ripresa la sposta sospendi(), dopo T11 riparte
        if p.stato != "in_attesa_risposta" or not seguiti.sollecito_dovuto(p):
            Scadenza.objects.filter(id=s.id).update(stato="annullata")  # WF-R31
            continue
        try:
            with transaction.atomic():
                seguiti.prepara(p, "sollecito", ora=ora)
                Scadenza.objects.filter(id=s.id).update(stato="rispettata")
        except Exception as e:  # una pratica in errore non blocca le scadenze delle altre
            log.warning("Sollecito non preparato per %s: %s", p.codice, e)
            with transaction.atomic():
                eventi.scrivi("pec.anomalia", dati={"codice": "SOLLECITO-NON-PREPARATO", "dettaglio": str(e)[:500],
                                                     "scadenza_id": s.id},
                              pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id,
                              riferimento=f"SOLLECITO-NON-PREPARATO:{s.id}")
            conta["errori"] += 1
            continue
        conta["solleciti"] += 1
    for s in aperte.filter(tipo="risposta_ente", scade_il__lt=oggi):
        p = s.pratica
        if p.stato in ("in_attesa_risposta", "sollecitata"):
            _superata(s, "riesame_da_decidere", "scadenza_S1", esito_parziale="silenzio")  # T20
            _promemoria_tar(p, s.scade_il)
            conta["s1"] += 1
        elif p.stato not in ("sospesa_controinteressati", "da_classificare"):
            Scadenza.objects.filter(id=s.id).update(stato="rispettata")
    for s in aperte.filter(tipo="riesame_rpct", scade_il__lt=oggi):
        p = s.pratica
        if p.stato == "riesame_inviato":
            _superata(s, "escalation_da_decidere", "scadenza_S2", esito_parziale="silenzio_rpct")  # T24
            _promemoria_tar(p, s.scade_il)
            conta["s2"] += 1
    for s in aperte.filter(tipo="potere_sostitutivo", scade_il__lt=oggi):
        if s.pratica.stato == "potere_sostitutivo":
            _superata(s, "escalation_da_decidere", "scadenza_S_ps", esito_parziale="silenzio")  # PS2
            conta["s_ps"] += 1
    for s in aperte.filter(tipo="ricorso_tar", scade_il__lt=oggi):
        _superata(s, None, "promemoria")
    conta["difensore"] = _difensore(aperte, oggi)
    conta["ferme"] = _ferme(ora)
    return conta


def _difensore(aperte, oggi: date) -> int:
    """S_dc superata senza pronuncia: T26 (``scadenza_S_dc``). S_conf superata: l'ente non ha confermato il diniego
    dopo il difensore civico, accesso consentito (art. 5 c. 8): revisione ``scadenza`` per la persona."""
    from aco.pratiche import revisioni

    n = 0
    for s in aperte.filter(tipo="difensore_civico", scade_il__lt=oggi):
        p = s.pratica
        if s.regola.startswith("S_dc"):
            if p.stato == "difensore_civico":
                _superata(s, "escalation_da_decidere", "scadenza_S_dc")  # T26
                n += 1
            else:
                Scadenza.objects.filter(id=s.id).update(stato="rispettata")
        else:
            _superata(s, None, "scadenza_S_conf")
            if p.stato not in ("chiusa", "annullata"):
                revisioni.apri("scadenza", f"S_conf del {s.scade_il:%d/%m/%Y} superata: l'ente non ha confermato il "
                               "diniego dopo il difensore civico, l'accesso è consentito (art. 5 c. 8): decidi",
                               pratica=p)
            n += 1
    return n


def _ferme(ora: datetime) -> int:
    """WF-R53: una pratica in ``riesame_da_decidere`` o ``escalation_da_decidere`` da 60 giorni senza decisione apre
    una revisione ``scadenza`` (nessuna chiusura automatica)."""
    from aco.core.models import Evento
    from aco.pratiche import revisioni

    n = 0
    limite = ora - timedelta(days=GIORNI_FERMA)
    for p in Pratica.objects.filter(stato__in=("riesame_da_decidere", "escalation_da_decidere")):
        ultimo = (Evento.objects.filter(pratica_id=p.id, tipo="pratica.stato_cambiato").order_by("-id")
                  .values_list("avvenuto_il", flat=True).first())
        if ultimo is None or ultimo > limite:
            continue
        motivo = f"{p.stato} da oltre {GIORNI_FERMA} giorni senza decisione (WF-R53)"
        if Revisione.objects.filter(pratica=p, tipo="scadenza", motivo=motivo, aperta_il__gte=ultimo).exists():
            continue  # già segnalata per questa sosta (anche se la persona l'ha chiusa)
        revisioni.apri("scadenza", motivo, pratica=p, ora=ora)
        n += 1
    return n


def riepilogo(pratica: Pratica) -> list[dict]:
    return [{"tipo": s.tipo, "scade_il": s.scade_il.isoformat(), "stato": s.stato, "stima": s.stima,
             "regola": s.regola} for s in pratica.scadenze.order_by("id")]
