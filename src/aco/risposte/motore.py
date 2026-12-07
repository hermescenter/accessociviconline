# SPDX-License-Identifier: AGPL-3.0-or-later
"""Chiamata all'LLM con un pacchetto di compito (05 LLM-R12, R13, R34, R37, R60): un solo punto d'uscita.

- libreria ``llm`` (extra ``[llm]``), temperatura 0, output vincolato allo schema del pacchetto;
- validazione con ``jsonschema``; una risposta non valida si ritenta **una volta** con l'errore (LLM-R13);
- **cache** per sha256 di (testo inviato, pacchetto, modello, parametri): la stessa chiave riusa la chiamata già
  registrata, senza richiamare il modello (LLM-R37);
- **registro**: ogni chiamata vera è una riga ``chiamata_llm`` con input e output nell'archivio (LLM-R34), token,
  durata e costo (LLM-R60; stimato a 4 caratteri per token se il fornitore non dà i token).
"""
import hashlib
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import jsonschema
from django.conf import settings

from aco.core import archivio
from aco.pratiche.models import ChiamataLlm
from aco.risposte.pacchetti import Pacchetto


@dataclass
class Esito:
    dati: dict
    chiamata: ChiamataLlm
    da_cache: bool
    errori_schema: list[str]


def disponibile() -> bool:
    """L'LLM si chiama solo se acceso in configurazione e se la libreria è installata (LLM-R03)."""
    if not settings.CONF.llm_attivo:
        return False
    try:
        import llm  # noqa: F401
    except ImportError:
        return False
    return True


def nome_modello() -> str:
    return settings.CONF.llm_modello or "predefinito"


def chiave(p: Pacchetto, testo: str) -> str:
    base = {"input": hashlib.sha256(testo.encode("utf-8")).hexdigest(), "pacchetto": p.sha256,
            "modello": nome_modello(), "parametri": p.parametri}
    return hashlib.sha256(json.dumps(base, sort_keys=True).encode("utf-8")).hexdigest()


def _json(grezza: str) -> dict:
    m = re.search(r"\{.*\}", grezza or "", re.S)
    d = json.loads(m.group(0) if m else grezza)
    if not isinstance(d, dict):
        raise ValueError("output non è un oggetto JSON")
    return d


def _errori_schema(d: dict, schema: dict) -> list[str]:
    v = jsonschema.Draft202012Validator(schema)
    return [f"{'/'.join(map(str, e.absolute_path)) or '(radice)'}: {e.message}"[:200]
            for e in sorted(v.iter_errors(d), key=lambda e: list(e.absolute_path))][:10]


def _una_chiamata(p: Pacchetto, testo: str) -> tuple[str, int, int | None, int | None]:
    import llm

    modello = llm.get_model(settings.CONF.llm_modello) if settings.CONF.llm_modello else llm.get_model()
    inizio = time.monotonic()
    try:
        r = modello.prompt(testo, schema=p.schema, temperature=p.parametri.get("temperatura", 0))
    except TypeError:  # modello senza opzione temperature
        r = modello.prompt(testo, schema=p.schema)
    grezza = r.text()
    durata = int((time.monotonic() - inizio) * 1000)
    t_in = t_out = None
    uso = getattr(r, "usage", None)
    if callable(uso):
        try:
            u = uso()
            t_in, t_out = getattr(u, "input", None), getattr(u, "output", None)
        except Exception:  # noqa: BLE001 — il conteggio dei token è facoltativo
            pass
    return grezza, durata, t_in, t_out


def costo(t_in: int | None, t_out: int | None, testo: str, grezza: str) -> float:
    """Euro della chiamata (LLM-R60); senza token dal fornitore, stima a 4 caratteri per token."""
    t_in = t_in if t_in is not None else len(testo) // 4
    t_out = t_out if t_out is not None else len(grezza) // 4
    c = settings.CONF
    return round((t_in * c.llm_prezzo_in_eur_mtok + t_out * c.llm_prezzo_out_eur_mtok) / 1_000_000, 6)


def chiama(p: Pacchetto, testo: str) -> Esito:
    """Una richiesta al modello (o alla cache). Solleva eccezioni di rete o di JSON: chi chiama ripiega."""
    k = chiave(p, testo)
    c = ChiamataLlm.objects.filter(chiave_cache=k, esito="ok").order_by("id").first()
    if c is not None and c.output_blob_id:
        return Esito(_json(archivio.leggi(c.output_blob_id).decode("utf-8")), c, True, [])
    grezza, durata, t_in, t_out = _una_chiamata(p, testo)
    try:
        dati = _json(grezza)
        errori = _errori_schema(dati, p.schema)
    except (ValueError, json.JSONDecodeError) as e:
        dati, errori = {}, [f"JSON non valido: {e}"[:200]]
    tentativo = testo
    if errori:  # LLM-R13: un solo nuovo tentativo con l'errore
        tentativo = testo + "\n\nLa risposta precedente non rispettava lo schema: " + "; ".join(errori) + \
            "\nRispondi di nuovo SOLO con un oggetto JSON valido."
        grezza, durata2, t_in2, t_out2 = _una_chiamata(p, tentativo)
        durata += durata2
        t_in = (t_in or 0) + (t_in2 or 0) if (t_in is not None or t_in2 is not None) else None
        t_out = (t_out or 0) + (t_out2 or 0) if (t_out is not None or t_out2 is not None) else None
        try:
            dati = _json(grezza)
            errori = _errori_schema(dati, p.schema)
        except (ValueError, json.JSONDecodeError) as e:
            dati, errori = {}, [f"JSON non valido: {e}"[:200]]
    ib = archivio.salva(tentativo.encode("utf-8"), tipo_mime="text/plain", privato=True, contiene_dati_personali=True)
    ob = archivio.salva(grezza.encode("utf-8"), tipo_mime="application/json", privato=True,
                        contiene_dati_personali=True)
    c = ChiamataLlm.objects.create(
        fornitore="llm", tipo_fornitore="llm", modello=nome_modello(), versione_istruzioni=p.identificativo,
        input_blob=ib, output_blob=ob, esito="schema_non_valido" if errori else "ok", token_input=t_in,
        token_output=t_out, durata_ms=durata, eseguita_il=datetime.now(timezone.utc),
        chiave_cache=None if errori else k, costo_eur=costo(t_in, t_out, tentativo, grezza))
    return Esito(dati, c, False, errori)
