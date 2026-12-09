# SPDX-License-Identifier: AGPL-3.0-or-later
"""Job periodici huey (spec 12 LOC-R30/R33), scoperti da djhuey.

Ogni job si spegne da config.toml ([lavori] nome = false) o con
ACO_LAVORI_DISATTIVATI=nome1,nome2. Un job spento resta registrato ma non fa nulla.
"""
import logging
import os
import tomllib

from django.conf import settings
from django.core.management import call_command
from huey import crontab
from huey.contrib.djhuey import db_periodic_task

log = logging.getLogger(__name__)

LAVORI = ("indicepa_settimanale", "pec_invia", "pec_leggi", "pec_anomalie", "scadenze", "pec_minimizza", "pec_taratura",
          "campagne_giro", "campagne_controlli", "risposte_interpreta", "risposte_descrivi",
          "webhook_consegna", "conservazione")


def _config_lavori() -> dict:
    percorso = settings.DATI / "config.toml"
    try:
        with open(percorso, "rb") as f:
            return tomllib.load(f).get("lavori", {})
    except FileNotFoundError:
        return {}
    except tomllib.TOMLDecodeError as e:
        log.warning("%s non è TOML valido (%s): job lasciati attivi", percorso, e)
        return {}


def attivo(nome: str) -> bool:
    if getattr(settings.CONF, "demo", False):  # 16 DEMO-R08: nell'istanza demo nessun job (niente PEC, ora vera)
        return False
    spenti = {x.strip() for x in os.environ.get("ACO_LAVORI_DISATTIVATI", "").split(",") if x.strip()}
    if nome in spenti or "tutti" in spenti:
        return False
    return bool(_config_lavori().get(nome, True))


def lavori_attivi() -> list[str]:
    return [n for n in LAVORI if attivo(n)]


def esegui_indicepa() -> bool:
    if not attivo("indicepa_settimanale"):
        log.info("Job indicepa_settimanale disattivato")
        return False
    call_command("importa_indicepa")
    return True


# Lunedì alle 03:17 ora di Roma (HUEY utc=False), orario di poco carico
@db_periodic_task(crontab(day_of_week="1", hour="3", minute="17"))
def indicepa_settimanale():
    return esegui_indicepa()


# ---------------------------------------------------------------- PEC (02 PEC-R03, R21, R60)

def esegui_pec(nome: str):
    """Corpo comune dei job PEC: niente dentro una richiesta web (PEC-R03)."""
    if not attivo(nome):
        log.info("Job %s disattivato", nome)
        return None
    from aco.pec import anomalie, invio, minimizza, ricezione, taratura
    from aco.pratiche import termini

    return {"pec_invia": invio.invia_tutte, "pec_leggi": ricezione.leggi_tutte,
            "pec_anomalie": anomalie.controlla, "scadenze": termini.controlla,
            "pec_minimizza": minimizza.esegui, "pec_taratura": taratura.controlla_tutte}[nome]()


@db_periodic_task(crontab(minute="*"))
def pec_invia():
    return esegui_pec("pec_invia")


@db_periodic_task(crontab(minute="*/2"))  # polling ogni 2 minuti (PEC-R21)
def pec_leggi():
    return esegui_pec("pec_leggi")


@db_periodic_task(crontab(minute="*/15"))  # regole a tempo (PEC-R60)
def pec_anomalie():
    return esegui_pec("pec_anomalie")


# ---------------------------------------------------------------- M3: termini e minimizzazione

@db_periodic_task(crontab(minute="*/15"))  # 03 WF-R28: scadenze, sollecito, S1/S2/S_ps
def scadenze():
    return esegui_pec("scadenze")


@db_periodic_task(crontab(minute="23"))  # 02 PEC-R23b: agisce solo se cancella_posta_estranea è attiva
def pec_minimizza():
    return esegui_pec("pec_minimizza")


@db_periodic_task(crontab(hour="0", minute="7"))  # 02 PEC-R05d: controllo giornaliero della taratura dei limiti
def pec_taratura():
    return esegui_pec("pec_taratura")


@db_periodic_task(crontab(minute="*/5"))
def campagne_giro():
    """04 SCH-R01/R02: mette in coda le pratiche delle campagne in invio, nella finestra 9-12."""
    if attivo("campagne_giro"):
        from aco.campagne import servizi

        return servizi.giro()


@db_periodic_task(crontab(minute="*/15"))
def campagne_controlli():
    """04 SCH-R40: sospensione per dinieghi di irragionevolezza > 2 %."""
    if attivo("campagne_controlli"):
        from aco.campagne import servizi

        return servizi.controlla_tutte()


@db_periodic_task(crontab(minute="*/15"))
def risposte_interpreta():
    """05: regole, LLM se attivo (spento di default), coda di revisione."""
    if attivo("risposte_interpreta"):
        from aco.risposte import interpreta

        return interpreta.interpreta_tutti()


@db_periodic_task(crontab(minute="*/15"))
def risposte_descrivi():
    """20 § 2bis (D-32): documenti di ogni messaggio in entrata registrati subito; scheda di ogni file con l'LLM."""
    if attivo("risposte_descrivi"):
        from aco.risposte import descrivi

        return descrivi.descrivi_tutti()


@db_periodic_task(crontab(minute="*"))
def webhook_consegna():
    """07 API-R27: consegne dei webhook e nuovi tentativi."""
    if attivo("webhook_consegna"):
        from aco.api import webhook

        return webhook.consegna_tutte()


@db_periodic_task(crontab(hour="2", minute="41"))
def conservazione():
    """07 PRIV-R11, SEC-R15, SEC-R16: IP scaduti, contatori, chiavi di idempotenza, ancora e verifica dell'audit."""
    if attivo("conservazione"):
        from aco.cli.comandi import conservazione as c

        return c()
