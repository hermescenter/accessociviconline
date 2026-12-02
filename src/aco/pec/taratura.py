# SPDX-License-Identifier: AGPL-3.0-or-later
"""Taratura prudente dei limiti di una casella (02 PEC-R05d; decisione di Fabio del 2/12/2026, D-27).

I gestori non pubblicano i limiti reali di molte caselle economiche né i testi SMTP dei superamenti (#6). La
taratura li scopre senza rischiare la casella:

1. **parte basso**: 2 al minuto, 20 all'ora, 50 al giorno (configurabili);
2. **aumenta piano**: dopo un giorno «provato» (invii ≥ 80 % del limite del giorno) senza segnali, i tre limiti
   crescono del ``passo`` (default 25 %), mai oltre il **massimo** configurato (default 10 / 120 / 500) né oltre i
   **limiti pubblicati** dal
   gestore nel preset (``config/preset-pec.yaml``, se la casella ne indica uno);
3. **si ferma al primo segnale**: errore di limite del fornitore, qualunque errore SMTP 4xx/5xx sull'invio (non le
   credenziali), non accettazione, ricevuta di accettazione in ritardo anomalo (> 10 minuti). Torna all'ultimo
   valore sicuro (l'ultimo giorno provato senza segnali; se non c'è, i valori iniziali), lo registra e smette di
   aumentare (``stato`` = ``fermata``);
4. ogni passo è un evento ``pec.taratura`` con il testo SMTP del segnale (alimenta l'issue #6).

Lo stato sta in ``casella_pec.taratura`` (JSON); i limiti in uso restano ``max_per_*``, che lo scheduler usa già.
"""
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from django.db import transaction
from django.db.models import F

from aco.core import eventi
from aco.pec.finestra import ROMA, giorno_roma

LIMITI = ("max_per_minuto", "max_per_ora", "max_per_giorno")
INIZIO = {"max_per_minuto": 2, "max_per_ora": 20, "max_per_giorno": 50}
MASSIMI = {"max_per_minuto": 10, "max_per_ora": 120, "max_per_giorno": 500}  # default del massimo, configurabile
PASSO = 0.25
SOGLIA_GIORNO_PROVATO = 0.8
RITARDO_ANOMALO = timedelta(minutes=10)
PRESET = Path(__file__).resolve().parents[3] / "config" / "preset-pec.yaml"


def limiti_preset(preset_id: str | None) -> dict:
    """Limiti pubblicati dal gestore per il preset (solo dati, PEC-R05c); {} se ignoto o file assente."""
    if not preset_id or not PRESET.exists():
        return {}
    d = yaml.safe_load(PRESET.read_text(encoding="utf-8"))
    for p in d.get("preset", []):
        if p["id"] == preset_id:
            return {k: v for k, v in (p.get("limiti_gestore") or {}).items() if k in LIMITI and v}
    return {}


def _massimi(casella, massimi: dict | None) -> dict:
    """Il massimo configurato (default ``MASSIMI``), mai sopra i limiti pubblicati dal gestore nel preset."""
    pubblicati = limiti_preset(casella.preset)
    out = {}
    for k in LIMITI:
        v = [x for x in ({**MASSIMI, **(massimi or {})}.get(k), pubblicati.get(k)) if x]
        out[k] = min(v) if v else None
    return out


def _evento(casella, ora, azione, **dati):
    eventi.scrivi("pec.taratura", avvenuto_il=ora, dati={"casella_id": casella.id, "casella": casella.indirizzo,
                                                         "azione": azione, **dati})


def _applica(casella, valori: dict) -> None:
    for k in LIMITI:
        setattr(casella, k, valori[k])


def avvia(casella, *, inizio: dict | None = None, massimi: dict | None = None, passo: float = PASSO,
          ora: datetime | None = None, attore: str = "sistema") -> dict:
    """Comincia (o ricomincia) la taratura: limiti ai valori iniziali, stato ``in_corso``."""
    ora = ora or datetime.now(timezone.utc)
    if not 0 < passo <= 1:
        raise ValueError("il passo va fra 0 e 1 (es. 0.25 = +25 % al giorno)")
    m = _massimi(casella, massimi)
    valori = {k: min(x for x in ((inizio or INIZIO)[k], m[k]) if x) for k in LIMITI}
    stato = {"stato": "in_corso", "inizio": valori, "valori": valori, "sicuro": None, "massimi": m, "passo": passo,
             "avviata_il": ora.isoformat(), "controllata_il": ora.isoformat(), "ultimo_segnale": None}
    with transaction.atomic():
        casella.taratura = stato
        _applica(casella, valori)
        casella.save(update_fields=["taratura", *LIMITI])
        _evento(casella, ora, "avviata", valori=valori, massimi=m, passo=passo, attore_richiesta=attore)
    return stato


def ferma(casella, *, ora: datetime | None = None, motivo: str = "manuale") -> None:
    ora = ora or datetime.now(timezone.utc)
    t = casella.taratura or {}
    if t.get("stato") != "in_corso":
        return
    with transaction.atomic():
        t.update(stato="fermata", fermata_il=ora.isoformat(), motivo=motivo)
        casella.taratura = t
        casella.save(update_fields=["taratura"])
        _evento(casella, ora, "fermata", motivo=motivo, valori={k: getattr(casella, k) for k in LIMITI})


def segnali(casella, da: datetime, a: datetime) -> list[dict]:
    """Segnali di un limite raggiunto fra ``da`` e ``a``: eventi SMTP della casella, non accettazioni, ritardi."""
    from aco.core.models import Evento
    from aco.pratiche.models import MessaggioPec, RicevutaPec

    out = []
    for ev in Evento.objects.filter(avvenuto_il__gt=da, avvenuto_il__lte=a, dati__casella_id=casella.id,
                                    tipo__in=["pec.limite_fornitore", "pec.errore"]).order_by("id"):
        if ev.tipo == "pec.errore" and ev.dati.get("classe") in ("credenziali", "rete"):
            continue
        out.append({"tipo": "limite_fornitore" if ev.tipo == "pec.limite_fornitore" else f"smtp_{ev.dati.get('classe')}",
                    "quando": ev.avvenuto_il.isoformat(), "risposta": (ev.dati.get("risposta") or "")[:500]})
    uscita = MessaggioPec.objects.filter(casella=casella, direzione="uscita", inviato_il__gt=da, inviato_il__lte=a)
    for m in uscita.filter(stato_pec="non_accettato"):
        out.append({"tipo": "non_accettazione", "quando": m.inviato_il.isoformat(), "risposta": m.smtp_esito or ""})
    lenti = RicevutaPec.objects.filter(messaggio__in=uscita, tipo="accettazione",
                                       data_certificata__gt=F("messaggio__inviato_il") + RITARDO_ANOMALO)
    for r in lenti.select_related("messaggio"):
        out.append({"tipo": "ritardo_accettazione", "quando": r.data_certificata.isoformat(),
                    "risposta": f"accettazione dopo {(r.data_certificata - r.messaggio.inviato_il)}"})
    return out


def segnale(casella, *, tipo: str, risposta: str, ora: datetime | None = None) -> bool:
    """Segnale ricevuto durante l'invio: torna subito all'ultimo valore sicuro. True se la taratura era in corso."""
    ora = ora or datetime.now(timezone.utc)
    casella.refresh_from_db()
    t = casella.taratura or {}
    if t.get("stato") != "in_corso":
        return False
    _torna_al_sicuro(casella, t, ora, [{"tipo": tipo, "quando": ora.isoformat(), "risposta": risposta[:500]}])
    return True


def _torna_al_sicuro(casella, t, ora, trovati):
    sicuro = t.get("sicuro") or t["inizio"]
    with transaction.atomic():
        t.update(stato="fermata", valori=sicuro, fermata_il=ora.isoformat(), motivo="segnale",
                 ultimo_segnale=trovati[0], controllata_il=ora.isoformat())
        casella.taratura = t
        _applica(casella, sicuro)
        casella.save(update_fields=["taratura", *LIMITI])
        _evento(casella, ora, "segnale", segnali=trovati[:20], tornata_a=sicuro)


def _cresci(valori: dict, passo: float, massimi: dict) -> dict:
    nuovi = {}
    for k in LIMITI:
        v = max(valori[k] + 1, math.ceil(valori[k] * (1 + passo)))
        nuovi[k] = min(v, massimi[k]) if massimi.get(k) else v
    nuovi["max_per_ora"] = min(nuovi["max_per_ora"], nuovi["max_per_giorno"])
    nuovi["max_per_minuto"] = min(nuovi["max_per_minuto"], nuovi["max_per_ora"])
    return nuovi


def controlla(casella, *, ora: datetime | None = None) -> str:
    """Controllo giornaliero (job ``pec_taratura``): segnali dall'ultimo controllo → torna al sicuro; giorno provato
    senza segnali → aumenta; altrimenti nulla. Idempotente nello stesso giorno."""
    from aco.pratiche.models import MessaggioPec

    ora = ora or datetime.now(timezone.utc)
    casella.refresh_from_db()
    t = casella.taratura or {}
    if t.get("stato") != "in_corso":
        return "nessuna"
    da = datetime.fromisoformat(t["controllata_il"])
    trovati = segnali(casella, da, ora)
    if trovati:
        _torna_al_sicuro(casella, t, ora, trovati)
        return "segnale"
    ieri = giorno_roma(ora) - timedelta(days=1)
    if giorno_roma(da) > ieri:
        return "già controllata oggi"
    inizio = datetime.combine(ieri, datetime.min.time(), tzinfo=ROMA)
    inviati = MessaggioPec.objects.filter(casella=casella, direzione="uscita", smtp_iniziato_il__gte=inizio,
                                          smtp_iniziato_il__lt=inizio + timedelta(days=1)).count()
    valori = {k: getattr(casella, k) for k in LIMITI}
    t["controllata_il"] = ora.isoformat()
    if inviati < SOGLIA_GIORNO_PROVATO * valori["max_per_giorno"]:
        casella.taratura = t
        casella.save(update_fields=["taratura"])
        return "giorno non provato"
    nuovi = _cresci(valori, t["passo"], t["massimi"])
    with transaction.atomic():
        t.update(sicuro=valori, valori=nuovi)
        tetto = t["massimi"].get("max_per_giorno")
        if nuovi == valori or (tetto and nuovi["max_per_giorno"] >= tetto):
            t.update(stato="completata", completata_il=ora.isoformat())
        casella.taratura = t
        _applica(casella, nuovi)
        casella.save(update_fields=["taratura", *LIMITI])
        _evento(casella, ora, "aumento" if t["stato"] == "in_corso" else "massimo_raggiunto", da=valori, a=nuovi,
                invii_giorno_provato=inviati)
    return "aumento" if t["stato"] == "in_corso" else "massimo raggiunto"


def controlla_tutte(*, ora: datetime | None = None) -> dict:
    from aco.pratiche.models import CasellaPec

    return {c.indirizzo: controlla(c, ora=ora) for c in CasellaPec.objects.exclude(taratura=None)
            if (c.taratura or {}).get("stato") == "in_corso"}


def riepilogo(casella) -> dict:
    t = casella.taratura or {}
    return {"casella": casella.indirizzo, "stato": t.get("stato", "mai avviata"),
            "in_uso": {k: getattr(casella, k) for k in LIMITI}, "sicuro": t.get("sicuro"), "massimi": t.get("massimi"),
            "passo": t.get("passo"), "ultimo_segnale": t.get("ultimo_segnale"), "avviata_il": t.get("avviata_il")}
