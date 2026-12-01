# SPDX-License-Identifier: AGPL-3.0-or-later
"""Impostazioni modificabili dall'interfaccia web (M5), salvate in ``parametro_istanza`` (01 § 6).

La configurazione (variabili ``ACO_*``, ``config.toml``) resta la più forte: se accende un'impostazione,
l'interfaccia la mostra accesa e non la spegne. I valori predefiniti sono **spenti** (decisione di Fabio
del 1/12/2026 per la cancellazione della posta estranea, PEC-R23b).
"""
from django.conf import settings
from django.db import transaction

from aco.core import eventi
from aco.core.models import ParametroIstanza

# nome -> (spiegazione, minimo, massimo)
INTERE = {
    "giorni_fra_richieste_per_ente": (
        "Al massimo 1 richiesta ogni N giorni allo stesso ente, su tutta la piattaforma: per non dare noia "
        "all'ente (decisione di Fabio, predefinito 7)", 7, 365),
}
INTERRUTTORI = {
    "cancella_posta_estranea": "Cancella dopo 24 ore il contenuto della posta estranea alle pratiche (restano "
                               "mittente, data e sha256). Spenta di default (02 PEC-R23b)",
}


def valore(nome: str, predefinito: int) -> int:
    p = ParametroIstanza.objects.filter(nome=nome).first()
    return p.valore if p else predefinito


def interruttore(nome: str) -> bool:
    """Acceso se lo accende la configurazione o se è stato acceso dall'interfaccia."""
    return bool(getattr(settings.CONF, nome, False)) or valore(nome, 0) == 1


def da_configurazione(nome: str) -> bool:
    return bool(getattr(settings.CONF, nome, False))


def imposta(nome: str, nuovo: int, *, attore: str) -> bool:
    """Salva il valore con un evento ``impostazione.cambiata``; False se non cambia nulla."""
    if nome in INTERE:
        spiegazione, lo, hi = INTERE[nome]
        if not lo <= int(nuovo) <= hi:
            raise ValueError(f"{nome}: valore fra {lo} e {hi}")
    elif nome in INTERRUTTORI:
        spiegazione, nuovo = INTERRUTTORI[nome], int(bool(nuovo))
    else:
        raise ValueError(f"impostazione sconosciuta: {nome}")
    with transaction.atomic():
        p = ParametroIstanza.objects.filter(nome=nome).first()
        prima = p.valore if p else None
        if prima == int(nuovo):
            return False
        ParametroIstanza.objects.update_or_create(nome=nome, defaults={"valore": int(nuovo),
                                                                       "spiegazione": spiegazione})
        eventi.scrivi("impostazione.cambiata", attore=attore, dati={"nome": nome, "prima": prima, "dopo": int(nuovo)})
    return True
