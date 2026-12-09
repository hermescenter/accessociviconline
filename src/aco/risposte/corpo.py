# SPDX-License-Identifier: AGPL-3.0-or-later
"""Corpo di un'email in tre parti per la vista degli scambi (08 OPS-R21, decisione D-32 del 9/12/2026).

- ``testo``: ciò che il mittente ha scritto in questo messaggio;
- ``citazione``: il messaggio precedente citato sotto («Il giorno … ha scritto:», «-----Messaggio originale-----»,
  intestazioni «Da:/Inviato:» di Outlook, righe che iniziano con «>»), da mostrare **ripiegato**;
- ``coda``: firma email dopo il separatore «-- » e avvertenze in calce (riservatezza, privacy, «prima di stampare»),
  da mostrare **ripiegata**.

Solo testo semplice: l'HTML arriva già ridotto a testo da ``estrai_testo.da_html`` (niente markup, script o stili).
Le regole sono poche e conservative: nel dubbio una riga resta nel testo. Logica di dominio (formule italiane della
PA), nessuna libreria: le librerie note (``email_reply_parser``, ``talon``) conoscono solo le formule inglesi.
"""
import re

_INIZIO_CITAZIONE = [re.compile(x, re.I) for x in (
    r"^-{2,}\s*(messaggio originale|original message|messaggio inoltrato|forwarded message|inizio messaggio inoltrato)",
    r"^(il giorno|in data|il)\s.{0,200}\b(ha scritto|hanno scritto|scrive)\s*:?\s*$",
    r"^on\s.{0,200}\bwrote\s*:?\s*$",
    r"^_{8,}\s*$",
)]
_DA = re.compile(r"^\*?(da|from)\s*:\*?\s+\S", re.I)
_DOPO_DA = re.compile(r"^\*?(inviato|data|sent|date|a|to|oggetto|subject)\s*:", re.I)
_AVVERTENZE = re.compile(
    r"(ai sensi del(l')?\s*(d\.?\s*lgs|decreto legislativo|regolamento|reg\.|gdpr)|"
    r"(questo|il presente) (messaggio|e-?mail|documento)[^.]{0,80}(riservat|confidenzial|destinat)|"
    r"le informazioni contenute (in|nel)|informativa (sul trattamento|privacy|sulla privacy)|"
    r"prima di stampare|rispetta l'ambiente|pensa all'ambiente|"
    r"this (e-?mail|message)[^.]{0,60}(confidential|intended)|"
    r"messaggio (generato|inviato) automaticamente|non rispondere a questo messaggio)", re.I)


def _inizio_citazione(righe: list[str]) -> int | None:
    for i, riga in enumerate(righe):
        r = riga.strip()
        if any(x.search(r) for x in _INIZIO_CITAZIONE):
            return i
        if _DA.match(r) and any(_DOPO_DA.match(x.strip()) for x in righe[i + 1:i + 5]):
            return i  # intestazione di Outlook: Da: … / Inviato: … / A: … / Oggetto: …
        if r.startswith(">") and all(x.strip().startswith(">") or not x.strip() for x in righe[i:]):
            return i  # da qui in fondo solo righe citate
    return None


def _inizio_coda(righe: list[str]) -> int | None:
    for i, riga in enumerate(righe):
        if riga.rstrip() in ("--", "-- ", "—"):
            return i
        if _AVVERTENZE.search(riga) and i > 0:
            return i
    return None


def dividi(testo: str) -> dict:
    """{testo, citazione, coda}: le ultime due vuote se non trovate. Il testo non resta mai vuoto per colpa
    delle regole: se tutto sembrerebbe citazione o coda, si mostra tutto come testo."""
    testo = (testo or "").replace("\r\n", "\n").strip()
    righe = testo.split("\n")
    citazione = ""
    i = _inizio_citazione(righe)
    if i:
        citazione = "\n".join(righe[i:]).strip()
        righe = righe[:i]
    coda = ""
    j = _inizio_coda(righe)
    if j:
        coda = "\n".join(righe[j:]).strip()
        righe = righe[:j]
    principale = "\n".join(righe).strip()
    if not principale:
        return {"testo": testo, "citazione": "", "coda": ""}
    return {"testo": re.sub(r"\n{3,}", "\n\n", principale), "citazione": citazione, "coda": coda}
