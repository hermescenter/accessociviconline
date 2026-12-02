# SPDX-License-Identifier: AGPL-3.0-or-later
"""Confronto con il ripiego (17 § 6): dopo un diniego o un accoglimento parziale, che cosa ci serviva comunque?

Regole deterministiche, nessun LLM: i motivi di diniego classificati (05) scelgono le voci di ripiego pertinenti
della pratica; la persona segna quali sono arrivate. Se tutte le voci pertinenti sono arrivate, la proposta è
«parziale, utile» (la pratica si chiude con esito ``parziale``); altrimenti la proposta è il riesame, con gli
argomenti già scritti. La decisione resta sempre umana (CAT-R33) e il riesame si invia con il flusso solito (03).
"""
import re
import unicodedata
from datetime import datetime, timezone

from django.db import transaction

from aco.campagne import categorie
from aco.core import eventi
from aco.pratiche import transizioni as tr
from aco.pratiche.models import Interpretazione, Pratica, ValutazioneRipiego

# motivi di diniego dello schema di 05 -> motivo ostativo del ripiego (modello-richiesta.md, clausola di ripiego)
MOTIVI_DINIEGO = {
    "5bis_c1_a": "sicurezza", "5bis_c1_b": "sicurezza", "5bis_c1_c": "sicurezza",
    "5bis_c2_a": "dati_personali", "5bis_c2_c": "interessi_economici",
    "richiesta_massiva": "onerosita", "richiesta_generica": "onerosita", "rielaborazione_necessaria": "onerosita",
    "dato_non_detenuto": "non_detenuto",
}
ESITI_PARZIALI = ("parziale", "diniego_motivato", "differita", "diniego_irragionevolezza")  # non il silenzio


class NonValutabile(Exception):
    pass


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return re.sub(r"\s+", " ", "".join(c for c in t if not unicodedata.combining(c)))


def _parole(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", _norm(t)) if len(w) >= 5}


def indizio(voce: str, testo: str) -> bool:
    """Aiuto alla lettura, mai decisione: almeno 60 % delle parole lunghe della voce compaiono nella risposta."""
    p = _parole(voce)
    return bool(p) and len(p & _parole(testo)) / len(p) >= 0.6


def _ultima_interpretazione(p: Pratica) -> Interpretazione | None:
    return (Interpretazione.objects.filter(messaggio__pratica=p).filter(applicata=True)
            .select_related("messaggio").order_by("-id").first())


def proposta(p: Pratica, *, testo: str | None = None, motivi_diniego: list[str] | None = None) -> dict:
    """Voci di ripiego pertinenti ai motivi del diniego (tutte se i motivi non sono riconosciuti), con l'indizio
    di presenza nel testo della risposta. Nessuna scrittura."""
    voci = categorie.ripiego_di(p.variabili or {})
    i = _ultima_interpretazione(p)
    if motivi_diniego is None:
        motivi_diniego = list((i.dati.get("motivi_diniego") if i else None) or [])
    if testo is None and i is not None:
        from aco.risposte import registro

        testo = registro.input_di(i.messaggio)[0]
    motivi = sorted({MOTIVI_DINIEGO[m] for m in motivi_diniego if m in MOTIVI_DINIEGO})
    pertinenti = [v for v in voci if v["motivo"] in motivi or v["motivo"] == "qualsiasi"] if motivi else list(voci)
    if motivi and not pertinenti:  # nessuna voce per quel motivo: valgono tutte
        pertinenti = list(voci)
    return {"pratica": p.codice, "motivi_diniego": motivi_diniego, "motivi": motivi,
            "messaggio_id": i.messaggio_id if i else None,
            "voci": [{"motivo": v["motivo"], "etichetta": categorie.MOTIVI_RIPIEGO[v["motivo"]][0], "voce": s,
                      "indizio": indizio(s, testo or "")} for v in categorie.ripiego_per_testo(pertinenti)
                     for s in v["serve"]],
            "regola": "nessun_ripiego" if not voci else "tutte le voci pertinenti ricevute = parziale, utile"}


def argomenti(mancanti: list[dict]) -> str:
    righe = "\n".join(f"- {m['voce']} ({m['etichetta']})" for m in mancanti)
    return ("Nella richiesta si era chiesto, in subordine ai documenti integrali, quanto basta anche in presenza dei "
            "limiti dell'art. 5-bis (accesso parziale, art. 5-bis, comma 4). Non è stato fornito neppure:\n" + righe +
            "\nSi chiede che il riesame consideri almeno questo sottoinsieme, che non incide sugli interessi tutelati.")


def valuta(p: Pratica, utente, ricevute: list[str], *, decisione: str | None = None, nota: str | None = None,
           attore: str | None = None) -> ValutazioneRipiego:
    """Registra il confronto. ``ricevute``: le voci (testo di ``proposta``) arrivate dall'ente.
    ``decisione`` None = quella delle regole; ``parziale_utile`` chiude la pratica (esito ``parziale``),
    ``riesame`` la lascia in ``riesame_da_decidere`` con gli argomenti pronti (03 T21 resta umana)."""
    attore = attore or f"utente:{utente.id}"
    p.refresh_from_db()
    if p.stato != "riesame_da_decidere" or p.esito_parziale not in ESITI_PARZIALI:
        raise NonValutabile(f"{p.codice}: il ripiego si valuta dopo un diniego o un accoglimento parziale "
                            f"classificato (stato {p.stato}, {p.esito_parziale or 'senza esito'})")
    prop = proposta(p)
    tutte = [v["voce"] for v in prop["voci"]]
    ignote = set(ricevute) - set(tutte)
    if ignote:
        raise NonValutabile(f"voci non presenti nel ripiego della pratica: {sorted(ignote)}")
    voci = [{"motivo": v["motivo"], "etichetta": v["etichetta"], "voce": v["voce"], "ricevuta": v["voce"] in ricevute}
            for v in prop["voci"]]
    mancanti = [v for v in voci if not v["ricevuta"]]
    regola = "nessun_ripiego" if not voci else ("parziale_utile" if not mancanti else "riesame")
    decisione = decisione or (regola if regola != "nessun_ripiego" else None)
    if decisione not in ("parziale_utile", "riesame"):
        raise NonValutabile("nessun ripiego nella pratica: scegli tu parziale_utile o riesame")
    if decisione == "parziale_utile" and regola == "riesame" and not nota:
        raise NonValutabile("mancano voci del ripiego: per chiudere come «parziale, utile» scrivi una nota")
    with transaction.atomic():
        v = ValutazioneRipiego.objects.create(
            pratica=p, messaggio_id=prop["messaggio_id"], motivi=prop["motivi"],
            voci=[{k: x[k] for k in ("motivo", "voce", "ricevuta")} for x in voci], proposta=regola,
            decisione=decisione, argomenti=argomenti(mancanti) if decisione == "riesame" and mancanti else None,
            nota=nota, autore=utente, creata_il=datetime.now(timezone.utc))
        eventi.scrivi("ripiego.valutato", attore=attore,
                      dati={"valutazione_id": v.id, "proposta": regola, "decisione": decisione,
                            "ricevute": sum(x["ricevuta"] for x in voci), "voci": len(voci)},
                      pratica_id=p.id, ente_id=p.ente_id, campagna_id=p.campagna_id,
                      pubblico=bool(p.campagna_id and p.campagna.pubblica))
        if decisione == "parziale_utile":
            tr.transita(p, "chiusa", "ripiego_soddisfatto", attore=attore, esito="parziale",
                        dettagli={"utile": True, "valutazione_id": v.id})
    return v


def ultima(p: Pratica) -> ValutazioneRipiego | None:
    return p.valutazioni_ripiego.order_by("-id").first()


def esito_dettaglio(p: Pratica) -> str | None:
    """«parziale_utile» se la pratica è chiusa come parziale dopo un ripiego soddisfatto (CAT-R34)."""
    v = ultima(p)
    if p.esito == "parziale" and v is not None and v.decisione == "parziale_utile":
        return "parziale_utile"
    return None


def argomenti_riesame(p: Pratica) -> str | None:
    """Argomenti dell'ultima valutazione con decisione «riesame», per il PDF del riesame."""
    v = ultima(p)
    return v.argomenti if v is not None and v.decisione == "riesame" else None
