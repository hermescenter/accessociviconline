# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pacchetti di compito per l'LLM (05 LLM-R35): un contratto unico, qualunque modello.

Un pacchetto sta in ``istruzioni/<compito>/vNNN/`` e contiene ``istruzioni.md.j2`` (Jinja2), ``schema.json``
(JSON Schema dell'output), ``esempi.jsonl`` (few-shot fissi, in ordine fisso; quelli sintetici marcati
``"sintetico": true``), ``parametri.toml`` (temperatura, seed, limite di input), ``LEGGIMI.md`` (scopo, limiti,
misura). Lo sha256 del pacchetto è il suo identificativo e si registra in ogni chiamata. Una versione pubblicata
non si modifica: un cambio crea ``vNNN+1`` e una riga in ``istruzioni/REGISTRO.md`` (LLM-R30, R39c).
"""
import hashlib
import json
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import jinja2

RADICE = Path(__file__).parent / "istruzioni"
FILE = ("istruzioni.md.j2", "schema.json", "esempi.jsonl", "parametri.toml", "LEGGIMI.md")
# versione attiva per compito (LLM-R31: la sceglie la configurazione; qui il default)
ATTIVI = {"interpreta": "v003", "estrai": "v001", "descrivi": "v001"}


class PacchettoNonValido(ValueError):
    pass


@dataclass(frozen=True)
class Pacchetto:
    compito: str
    versione: str
    cartella: Path
    sha256: str
    schema: dict
    parametri: dict
    esempi: tuple

    @property
    def identificativo(self) -> str:
        """Es. ``interpreta-v002@1a2b3c4d5e6f``: compito, versione e impronta del contenuto."""
        return f"{self.compito}-{self.versione}@{self.sha256[:12]}"

    def componi(self, **variabili) -> str:
        """Istruzioni con le variabili; gli esempi entrano sempre, in ordine fisso."""
        amb = jinja2.Environment(undefined=jinja2.StrictUndefined, autoescape=False, keep_trailing_newline=True,
                                 trim_blocks=True, lstrip_blocks=True)
        modello = amb.from_string((self.cartella / "istruzioni.md.j2").read_text(encoding="utf-8"))
        return modello.render(esempi=self.esempi, **variabili)


def impronta(cartella: Path) -> str:
    h = hashlib.sha256()
    for nome in FILE:
        h.update(nome.encode() + b"\0" + (cartella / nome).read_bytes() + b"\0")
    return h.hexdigest()


@cache
def carica(compito: str, versione: str | None = None) -> Pacchetto:
    versione = versione or ATTIVI[compito]
    cartella = RADICE / compito / versione
    mancanti = [n for n in FILE if not (cartella / n).exists()]
    if mancanti:
        raise PacchettoNonValido(f"{compito}/{versione}: mancano {', '.join(mancanti)} (LLM-R35)")
    esempi = []
    for n, riga in enumerate((cartella / "esempi.jsonl").read_text(encoding="utf-8").splitlines(), 1):
        if riga.strip():
            e = json.loads(riga)
            if "sintetico" not in e:
                raise PacchettoNonValido(f"{compito}/{versione} esempi.jsonl:{n}: manca «sintetico»")
            esempi.append(e)
    parametri = tomllib.loads((cartella / "parametri.toml").read_text(encoding="utf-8"))
    return Pacchetto(compito, versione, cartella, impronta(cartella),
                     json.loads((cartella / "schema.json").read_text(encoding="utf-8")), parametri, tuple(esempi))
