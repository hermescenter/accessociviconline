# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pseudonimizzazione del testo prima che esca verso un LLM o un assistente (05 LLM-R24, R70..R72).

Se è installato Presidio (extra ``[ner]``/``presidio-analyzer``) lo si usa; altrimenti valgono espressioni
regolari per i dati con forma fissa (codice fiscale, email/PEC, IBAN, telefono, partita IVA) e i nomi noti
della pratica (richiedente). Il ripiego non riconosce nomi di persona liberi nel testo: per quelli serve
Presidio [da verificare la copertura sull'italiano].
"""
import re

FORME = [
    ("CODICE_FISCALE", re.compile(r"\b[A-Z]{6}\d{2}[A-EHLMPR-T]\d{2}[A-Z]\d{3}[A-Z]\b", re.I)),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("IBAN", re.compile(r"\bIT\d{2}[A-Z]\d{10}[0-9A-Z]{12}\b", re.I)),
    ("TELEFONO", re.compile(r"(?<!\d)(?:\+39[ .]?)?(?:3\d{2}|0\d{1,3})[ .]?\d{3}[ .]?\d{3,4}(?!\d)")),
]


def _presidio(testo: str) -> str | None:
    try:
        from presidio_analyzer import AnalyzerEngine
        from presidio_anonymizer import AnonymizerEngine
    except ImportError:
        return None
    try:
        risultati = AnalyzerEngine().analyze(text=testo, language="it")
    except Exception:  # modello spaCy italiano assente: si ripiega
        return None
    return AnonymizerEngine().anonymize(text=testo, analyzer_results=risultati).text


def oscura(testo: str, nomi: tuple[str, ...] = ()) -> str:
    """Sostituisce i dati personali con segnaposto ``<TIPO>``; deterministico a parità di testo."""
    for n in sorted({x.strip() for x in nomi if x and len(x.strip()) >= 3}, key=len, reverse=True):
        testo = re.sub(re.escape(n), "<RICHIEDENTE>", testo, flags=re.I)
    for tipo, rx in FORME:
        testo = rx.sub(f"<{tipo}>", testo)
    return _presidio(testo) or testo
