# SPDX-License-Identifier: AGPL-3.0-or-later
"""Istantanea pubblica dei dati dell'istanza (08 DL-R06..R09, decisione di Fabio del 13/12/2026, #24).

Contiene **solo la proiezione pubblica**: le stesse letture dell'API pubblica (``aco.api.letture``, DL-R04), mai la
cartella dati. Per ogni campagna pubblica uscita dalla bozza: ``campagna.json``, ``pratiche.csv`` e
``pratiche.jsonl`` (DL-R01), ``log.jsonl`` (eventi pubblici), ``statistiche.json``, ``kpi.json`` (solo aggregati),
``documenti.csv`` e ``documenti/<sha256>`` (solo le copie oscurate pubblicate, 15). In testa: ``campagne.json``,
``registro.jsonl`` (registro pubblico), ``categorie/`` (categorie di richiesta, 17 CAT-R07), ``manifest.json`` con
sha256 e dimensione di ogni file e ``LEGGIMI.md``.

``controlla`` è bloccante (DL-R08): nessun file fuori dall'elenco ammesso; nessun documento che non sia una copia
oscurata pubblicata; nessuna stringa riservata letta dal database (codici fiscali e dati personali dei richiedenti,
caselle PEC di persone fisiche, credenziali, segreti dei webhook, impronte dei token, email degli utenti, codici di
campagne e pratiche non pubbliche, chiavi private). Il controllo legge il database dell'istanza: le stringhe riservate
restano in memoria e non si scrivono mai.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path

FORMATO = "aco.istantanea-pubblica/1"
CAMPI_PRATICHE = ["codice", "campagna", "codice_ipa", "ente", "regione", "stato", "esito", "esito_parziale",
                  "creata_il", "consegnata_il", "chiusa_il", "giorni_alla_chiusura"]
FILE_CAMPAGNA = {"campagna.json", "pratiche.csv", "pratiche.jsonl", "log.jsonl", "statistiche.json", "kpi.json",
                 "documenti.csv"}
FILE_RADICE = {"campagne.json", "registro.jsonl", "manifest.json", "LEGGIMI.md"}
RE_SHA = re.compile(r"[0-9a-f]{64}")
RE_PRATICA = re.compile(r"\bACO-\d{4}-[0-9A-Z]{6}\b")
RE_CHIAVE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")


class IstantaneaNonValida(Exception):
    pass


def _json(x) -> str:
    return json.dumps(x, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


def _jsonl(righe) -> str:
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n" for r in righe)


def _scrivi(p: Path, testo: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(testo, encoding="utf-8", newline="\n")


def _giorni(p) -> int | None:
    if p.data_consegna and p.chiusa_il:
        return (p.chiusa_il - p.data_consegna).days
    return None


def documenti_pubblicati(campagna):
    """Le copie oscurate che le pagine pubbliche servono (``web.pubblico.documento``): stesso filtro."""
    from aco.pratiche.models import DocumentoRicevuto

    return (DocumentoRicevuto.objects.filter(pratica__campagna=campagna, pubblico=True,
                                             oscuramento__in=("fatto", "non_serve"), blob_oscurato__isnull=False)
            .select_related("pratica").order_by("id"))


def esporta(out: Path) -> dict:
    """Scrive l'istantanea in ``out`` (che non deve esistere o deve essere vuota) e la controlla. Restituisce i
    conteggi. Se il controllo fallisce la cartella resta, per l'esame, ma l'eccezione blocca la pubblicazione."""
    from aco.api import letture as L
    from aco.campagne import categorie
    from aco.core import archivio
    from aco.risposte import kpi

    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise IstantaneaNonValida(f"la cartella {out} non è vuota")
    out.mkdir(parents=True, exist_ok=True)
    conteggi = {"campagne": 0, "pratiche": 0, "eventi": 0, "documenti": 0, "categorie": 0}
    elenco = []
    for c in L.campagne_pubbliche().order_by("codice"):
        d = out / "campagne" / c.codice
        _scrivi(d / "campagna.json", _json(L.campagna(c)))
        elenco.append(L.campagna(c))
        pratiche = list(L.pratiche_pubbliche(c.codice))
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=CAMPI_PRATICHE, lineterminator="\n")
        w.writeheader()
        for p in pratiche:
            w.writerow({"codice": p.codice, "campagna": c.codice, "codice_ipa": p.ente.codice_ipa,
                        "ente": p.ente.denominazione, "regione": p.ente.regione or "", "stato": p.stato,
                        "esito": p.esito or "", "esito_parziale": p.esito_parziale or "",
                        "creata_il": L._iso(p.creata_il) or "", "consegnata_il": L._iso(p.data_consegna) or "",
                        "chiusa_il": L._iso(p.chiusa_il) or "", "giorni_alla_chiusura": _giorni(p) or ""})
        _scrivi(d / "pratiche.csv", buf.getvalue())
        _scrivi(d / "pratiche.jsonl", _jsonl(L.pratica_pubblica(p) for p in pratiche))
        eventi = [L.evento(e) for e in L.eventi_pubblici(c.codice)]
        _scrivi(d / "log.jsonl", _jsonl(eventi))
        _scrivi(d / "statistiche.json", _json(L.statistiche(c.codice)))
        _scrivi(d / "kpi.json", _json(kpi.kpi_campagna(c, solo_pubblici=True)))
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(["sha256", "pratica", "documento_id", "nome_file"])
        for doc in documenti_pubblicati(c):
            sha = doc.blob_oscurato_id
            f = d / "documenti" / sha
            if not f.exists():
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(archivio.leggi(sha))
            w.writerow([sha, doc.pratica.codice, doc.id, doc.nome_file or ""])
            conteggi["documenti"] += 1
        _scrivi(d / "documenti.csv", buf.getvalue())
        conteggi["campagne"] += 1
        conteggi["pratiche"] += len(pratiche)
        conteggi["eventi"] += len(eventi)
    _scrivi(out / "campagne.json", _json(elenco))
    _scrivi(out / "registro.jsonl", _jsonl(L.evento(e) for e in L.registro_pubblico()))
    for voce in categorie.elenco():
        cv = categorie.trova(f"{voce['codice']}@{voce['versione']}")
        _scrivi(out / "categorie" / f"{voce['codice']}.json", _json(categorie.documento(cv)))
        conteggi["categorie"] += 1
    _scrivi(out / "LEGGIMI.md", _leggimi(conteggi))
    _scrivi(out / "manifest.json", _json(_manifest(out, conteggi)))
    controlla(out)
    return conteggi


def _manifest(out: Path, conteggi: dict) -> dict:
    file = []
    for p in sorted(x for x in out.rglob("*") if x.is_file() and x.name != "manifest.json"):
        b = p.read_bytes()
        file.append({"percorso": p.relative_to(out).as_posix(), "sha256": hashlib.sha256(b).hexdigest(),
                     "byte": len(b)})
    return {"formato": FORMATO, "creata_il": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "conteggi": conteggi, "licenza": "CC BY 4.0 [proposta, 08 DL-R03]", "file": file}


def _leggimi(n: dict) -> str:
    return f"""# Istantanea pubblica di Accesso Civico Online

Formato `{FORMATO}` (spec 08 DL-R06..R09). Contiene solo ciò che l'istanza pubblica già con l'API pubblica: campagne
pubbliche ({n['campagne']}), pratiche senza dati del richiedente ({n['pratiche']}), eventi pubblici ({n['eventi']}),
copie oscurate dei documenti pubblicati dopo la revisione umana ({n['documenti']}), categorie di richiesta
({n['categorie']}). Mai la cartella dati: niente campagne private, documenti d'identità, firme, credenziali PEC,
token o risposte non oscurate.

- `campagne/<codice>/pratiche.csv`: una riga per pratica (ente, codice IPA, regione, stato, esito, date, giorni).
- `campagne/<codice>/log.jsonl`: eventi pubblici della campagna, con `hash` della catena.
- `campagne/<codice>/documenti/<sha256>`: file pubblicati, il nome è lo sha256; `documenti.csv` li collega alle pratiche.
- `registro.jsonl`: registro pubblico di tutte le campagne pubbliche e ancore dell'audit.
- `manifest.json`: sha256 e dimensione di ogni file.

Codice: https://github.com/hermescenter/accessociviconline
"""


# ---------------------------------------------------------------- controllo bloccante (DL-R08)

def _riservate() -> tuple[set[str], set[str], set[str], set[str]]:
    """(stringhe riservate, codici di campagne non pubbliche, codici di pratiche pubblicabili, documenti
    pubblicabili) dal database. In memoria."""
    from aco.api import letture as L
    from aco.core.models import Utente
    from aco.pratiche.models import ApiToken, Campagna, CasellaPec, Pratica, Richiedente, Webhook

    s: set[str] = set()

    def ag(v):
        if isinstance(v, dict):
            for x in v.values():
                ag(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                ag(x)
        elif v is not None and len(str(v).strip()) >= 6:
            s.add(str(v).strip())

    for r in Richiedente.objects.all():
        ag(r.codice_fiscale)
        ag(r.dati_personali)
        if r.tipo == "persona_fisica":
            ag(r.denominazione)
    for c in CasellaPec.objects.select_related("richiedente"):
        ag(c.password)
        if c.richiedente.tipo == "persona_fisica":
            ag(c.indirizzo)
            ag(c.utente)
    ag([w.segreto for w in Webhook.objects.all()])
    ag([t.hash for t in ApiToken.objects.all()])
    ag([u.email for u in Utente.objects.all()])
    pubbliche = set(L.campagne_pubbliche().values_list("id", flat=True))
    ag([c.ident_esterno for c in Campagna.objects.exclude(id__in=pubbliche)])
    # I codici delle campagne non pubbliche si cercano a parte: le categorie di richiesta (pubbliche, CAT-R07) possono
    # avere lo stesso codice di una campagna privata o citarlo in `applica_a`.
    campagne_private = set(Campagna.objects.exclude(id__in=pubbliche).values_list("codice", flat=True))
    ammesse = set(Pratica.objects.filter(campagna_id__in=pubbliche).values_list("codice", flat=True))
    documenti = set()
    for c in L.campagne_pubbliche():
        documenti |= set(documenti_pubblicati(c).values_list("blob_oscurato_id", flat=True))
    return s, campagne_private, ammesse, documenti


def controlla(out: Path) -> list[str]:
    """Solleva ``IstantaneaNonValida`` con l'elenco dei problemi; restituisce [] se l'istantanea si può pubblicare."""
    out = Path(out)
    riservate, campagne_private, pratiche_ammesse, documenti_ammessi = _riservate()

    def regex(stringhe, confini=False):
        if not stringhe:
            return None
        alt = "|".join(re.escape(x) for x in sorted(stringhe, key=len, reverse=True))
        return re.compile(rf"(?<![\w-])(?:{alt})(?![\w-])" if confini else alt, re.IGNORECASE)

    rx, rx_campagne = regex(riservate), regex(campagne_private, confini=True)
    problemi = []
    for p in sorted(x for x in out.rglob("*") if x.is_file()):
        rel = p.relative_to(out).as_posix()
        parti = rel.split("/")
        if len(parti) == 1:
            ok = rel in FILE_RADICE
        elif parti[0] == "categorie":
            ok = len(parti) == 2 and rel.endswith(".json")
        elif parti[0] == "campagne" and len(parti) == 3:
            ok = parti[2] in FILE_CAMPAGNA
        elif parti[0] == "campagne" and len(parti) == 4 and parti[2] == "documenti":
            ok = bool(RE_SHA.fullmatch(parti[3])) and parti[3] in documenti_ammessi \
                and hashlib.sha256(p.read_bytes()).hexdigest() == parti[3]
            if not ok:
                problemi.append(f"{rel}: non è una copia oscurata pubblicata")
            continue  # i documenti pubblicati sono già passati dalla revisione umana (15): non si leggono qui
        else:
            ok = False
        if not ok:
            problemi.append(f"{rel}: file non ammesso")
            continue
        testo = p.read_text(encoding="utf-8", errors="replace")
        if RE_CHIAVE.search(testo):
            problemi.append(f"{rel}: chiave privata")
        if rx is not None and (m := rx.search(testo)):
            problemi.append(f"{rel}: stringa riservata dal database alla posizione {m.start()} (non la riporto)")
        if rx_campagne is not None and parti[0] not in ("categorie", "manifest.json") and rx_campagne.search(testo):
            problemi.append(f"{rel}: codice di una campagna non pubblica")
        estranee = {c for c in RE_PRATICA.findall(testo) if c not in pratiche_ammesse}
        if estranee:
            problemi.append(f"{rel}: {len(estranee)} codici di pratiche non pubbliche")
    if problemi:
        raise IstantaneaNonValida("\n".join(problemi))
    return []
