# SPDX-License-Identifier: AGPL-3.0-or-later
"""Testo di un messaggio dell'ente (05 § 9, estrazione completa in ``estrai_testo``) e normalizzazione (LLM-R20)."""
import re
import unicodedata

from aco.risposte import estrai_testo as et


def estrai(dati: bytes) -> str:
    """Testo completo di un messaggio: corpo, poi ogni documento con la sua intestazione (05 § 9, LLM-R83)."""
    return et.componi(et.documenti(dati))


def del_messaggio(m) -> str:
    """Il messaggio originale dell'ente (postacert.eml) se c'è, altrimenti la busta; documenti registrati (20)."""
    from aco.risposte import documenti

    return et.componi(documenti.del_messaggio(m))


_APICI = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "«": '"', "»": '"'})


def normalizza(t: str) -> str:
    """NFKC, parole spezzate a fine riga, apici uniformi, spazi compressi, minuscole (05 LLM-R20)."""
    t = unicodedata.normalize("NFKC", t or "").translate(_APICI)
    t = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", t)
    return re.sub(r"\s+", " ", t).strip().lower()
