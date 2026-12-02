#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Controllo del sito e della specifica (AGENTS.md § 2): niente push con il sito disallineato.

Controlla, senza dipendenze esterne (solo libreria standard):

1. link interni: ogni link relativo di docs/, README.md, DECISIONI.md e AGENTS.md porta a un file
   che esiste (un link a ``x.html`` vale se esiste ``x.md``; ``dir/`` se esiste ``dir/index.md``
   o ``dir/index.html``); anche i link ``{{ '/x' | relative_url }}`` dei template Liquid, le voci
   della navigazione e gli URL assoluti del sito in llms.txt;
2. versioni: ogni pagina di docs/spec/ (e ogni pagina di docs/ con una riga «**Versione X.Y**»)
   ha la versione in testa, un «Registro delle revisioni», e la versione in testa non è più vecchia
   dell'ultima voce del registro;
3. llms.txt: ogni pagina di docs/ (.md e .html) compare in llms.txt o è esclusa in ESCLUSE con il motivo;
4. indice della specifica: ogni sezione docs/spec/NN-*.md è nella tabella delle sezioni; ogni
   requisito citato nell'indice (``XXX-Rnn``) è definito in una sezione; la tabella «Requisiti
   per sezione» riporta i conteggi calcolati da questo script (``--conta`` li stampa).

Uso: ``python tools/controlla_docs.py [--radice DIR] [--conta]``. Esce con 1 se trova problemi.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

URL_SITO = "https://hermescenter.github.io/accessociviconline/"

# Pagine di docs/ che non vanno in llms.txt, con il motivo (percorso relativo a docs/).
# Esempio: ESCLUSE = {"bozze/vecchia.md": "pagina storica, non più linkata"}
ESCLUSE: dict[str, str] = {}

# Cartelle di docs/ che non sono pagine del sito.
CARTELLE_NON_PAGINE = {"_layouts", "_includes", "assets", "png"}
# File esclusi dalla build Jekyll (docs/_config.yml, exclude).
FILE_NON_PAGINE = {"mockup/README.md"}

RE_LINK_MD = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
RE_HREF = re.compile(r"""(?:href|src)\s*=\s*["']([^"'{}]+)["']""")
RE_LIQUID = re.compile(r"""['"](/[^'"]*)['"]\s*\|\s*(?:relative_url|absolute_url)""")
RE_VOCI = re.compile(r"""\|(/[A-Za-z0-9_./#-]*)""")
RE_CODICE_BLOCCO = re.compile(r"^(```|~~~).*?^\1", re.S | re.M)
RE_CODICE_LINEA = re.compile(r"`[^`\n]*`")
RE_VERSIONE_TESTA = re.compile(r"\*\*Versione (\d+)\.(\d+)\b")
RE_INIZIO_REGISTRO = re.compile(
    r"^(?:#{2,4} (?:\d+\. )?(?:Registro delle revisioni|Revisione(?:\s*\(?[\d./]+.*)?$)|.*Registro delle revisioni)", re.M
)
RE_VOCE_REGISTRO = re.compile(
    r"\b(\d+)\.(\d+)\s*(?:\*\*\s*)?(?:\(|\|)\s*(?:\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})"
)
RE_REQ = re.compile(r"\b([A-Z]{2,5}-R\d+[a-z]?)\b")
RE_REQ_DEF = re.compile(r"^(?:#{1,4} |- |\| )?\**([A-Z]{2,5}-R\d+[a-z]?)\b", re.M)


def _senza_codice(testo: str) -> str:
    return RE_CODICE_LINEA.sub("", RE_CODICE_BLOCCO.sub("", testo))


def _pagine(docs: Path) -> list[Path]:
    out = []
    for p in sorted(docs.rglob("*")):
        if p.suffix not in (".md", ".html") or not p.is_file():
            continue
        rel = p.relative_to(docs)
        if set(rel.parts[:-1]) & CARTELLE_NON_PAGINE or rel.as_posix() in FILE_NON_PAGINE:
            continue
        out.append(p)
    return out


def _risolve(base: Path, destinazione: str, radice: Path) -> bool:
    """True se il link relativo porta a un file esistente (con le equivalenze di Jekyll)."""
    percorso = destinazione.split("#", 1)[0].split("?", 1)[0]
    if not percorso:
        return True  # solo ancora nella stessa pagina
    t = (base / percorso) if not percorso.startswith("/") else (radice / percorso.lstrip("/"))
    candidati = [t]
    if percorso.endswith("/") or t.is_dir():
        candidati += [t / "index.md", t / "index.html"]
    if t.suffix == ".html":
        candidati.append(t.with_suffix(".md"))
    if t.suffix == "":
        candidati += [t.with_suffix(".md"), t.with_suffix(".html")]
    return any(c.is_file() for c in candidati)


def _esterno(d: str) -> bool:
    return bool(re.match(r"^[a-z][a-z0-9+.-]*:", d, re.I)) or d.startswith("//") or d.startswith("{{")


def controlla_link(radice: Path) -> list[str]:
    docs = radice / "docs"
    errori = []
    file = _pagine(docs) + [p for p in (radice / "README.md", radice / "DECISIONI.md", radice / "AGENTS.md") if p.is_file()]
    file += [p for p in (docs / "_layouts").glob("*.html")] if (docs / "_layouts").is_dir() else []
    for f in file:
        testo = f.read_text(encoding="utf-8")
        pulito = _senza_codice(testo) if f.suffix == ".md" else testo
        dentro_docs = docs in f.parents
        # nei template Liquid i percorsi assoluti partono da docs/ (baseurl)
        for d in RE_LINK_MD.findall(pulito) + RE_HREF.findall(pulito):
            if _esterno(d) or d.startswith("mailto:"):
                continue
            if not _risolve(f.parent, d, docs if dentro_docs else radice):
                errori.append(f"link rotto in {f.relative_to(radice).as_posix()}: {d}")
        if dentro_docs:
            for d in RE_LIQUID.findall(testo):
                if not _risolve(docs, d, docs):
                    errori.append(f"link rotto in {f.relative_to(radice).as_posix()}: {{{{ '{d}' | relative_url }}}}")
            for riga in testo.splitlines():
                if "{% assign" in riga and "split" in riga:
                    for d in RE_VOCI.findall(riga):
                        if not _risolve(docs, d, docs):
                            errori.append(f"voce di navigazione rotta in {f.relative_to(radice).as_posix()}: {d}")
    llms = docs / "llms.txt"
    if llms.is_file():
        for u in re.findall(re.escape(URL_SITO) + r"([^)\s]*)", llms.read_text(encoding="utf-8")):
            if not _risolve(docs, "/" + u if u else "/", docs):
                errori.append(f"URL del sito rotto in llms.txt: {URL_SITO}{u}")
    return errori


def _versioni_registro(testo: str) -> list[tuple[int, int]] | None:
    m = RE_INIZIO_REGISTRO.search(testo)
    if not m:
        return None
    return [(int(a), int(b)) for a, b in RE_VOCE_REGISTRO.findall(testo[m.start():])]


def controlla_versioni(radice: Path) -> list[str]:
    docs = radice / "docs"
    errori = []
    for f in _pagine(docs):
        if f.suffix != ".md":
            continue
        rel = f.relative_to(radice).as_posix()
        testo = f.read_text(encoding="utf-8")
        testa = "\n".join(testo.splitlines()[:15])
        mv = RE_VERSIONE_TESTA.search(testa)
        e_spec = f.parent == docs / "spec"
        if not mv:
            if e_spec:
                errori.append(f"{rel}: manca la riga «**Versione X.Y (data)**» in testa")
            continue
        if "Registro delle revisioni" not in testo:
            errori.append(f"{rel}: manca il «Registro delle revisioni»")
            continue
        voci = _versioni_registro(testo) or []
        if not voci:
            errori.append(f"{rel}: il registro delle revisioni non ha voci con versione e data")
            continue
        testa_v = (int(mv.group(1)), int(mv.group(2)))
        ultima = max(voci)
        if testa_v < ultima:
            errori.append(
                f"{rel}: versione in testa {testa_v[0]}.{testa_v[1]} più vecchia dell'ultima del registro {ultima[0]}.{ultima[1]}"
            )
        elif testa_v not in voci:
            errori.append(f"{rel}: la versione in testa {testa_v[0]}.{testa_v[1]} non ha una voce nel registro")
    return errori


def _url_pagina(rel: str) -> str:
    if rel.endswith("index.md") or rel.endswith("index.html"):
        return rel.rsplit("index.", 1)[0]
    return rel.rsplit(".", 1)[0] + ".html"


def controlla_llms(radice: Path) -> list[str]:
    docs = radice / "docs"
    llms = docs / "llms.txt"
    if not llms.is_file():
        return ["docs/llms.txt mancante"]
    testo = llms.read_text(encoding="utf-8")
    citati = set(re.findall(re.escape(URL_SITO) + r"([^)\s#]*)", testo))
    errori = []
    for f in _pagine(docs):
        rel = f.relative_to(docs).as_posix()
        if rel in ESCLUSE:
            continue
        if _url_pagina(rel) not in citati:
            errori.append(f"docs/{rel} non compare in llms.txt ({URL_SITO}{_url_pagina(rel)}) né in ESCLUSE di tools/controlla_docs.py")
    for rel in ESCLUSE:
        if not (docs / rel).is_file():
            errori.append(f"ESCLUSE cita una pagina che non esiste: docs/{rel}")
    return errori


def conta_requisiti(spec: Path) -> dict[str, int]:
    out = {}
    for f in sorted(spec.glob("[0-9][0-9]-*.md")):
        out[f.name[:2]] = len(set(RE_REQ_DEF.findall(_senza_codice(f.read_text(encoding="utf-8")))))
    return out


def controlla_indice(radice: Path) -> list[str]:
    spec = radice / "docs" / "spec"
    indice = spec / "index.md"
    if not indice.is_file():
        return ["docs/spec/index.md mancante"]
    testo = indice.read_text(encoding="utf-8")
    errori = []
    sezioni = sorted(spec.glob("[0-9][0-9]-*.md"))
    for f in sezioni:
        if f"]({f.name})" not in testo:
            errori.append(f"docs/spec/index.md: la sezione {f.name} manca dalla tabella delle sezioni")
    definiti = set()
    for f in sezioni:
        definiti |= set(RE_REQ_DEF.findall(_senza_codice(f.read_text(encoding="utf-8"))))
    citati_altrove = set()
    for f in sezioni:
        citati_altrove |= set(RE_REQ.findall(f.read_text(encoding="utf-8")))
    for r in sorted(set(RE_REQ.findall(testo))):
        if r not in definiti:
            errori.append(f"docs/spec/index.md cita {r}, che non è definito in nessuna sezione")
    # tabella «Requisiti per sezione»: | NN | prefissi | numero |
    conti = conta_requisiti(spec)
    tabella = {m.group(1): int(m.group(2)) for m in re.finditer(r"^\| (\d\d) \|[^|\n]*\| (\d+) \|$", testo, re.M)}
    if tabella or conti:
        for n, c in conti.items():
            if n not in tabella:
                errori.append(f"docs/spec/index.md § 3: manca la riga della sezione {n} ({c} requisiti)")
            elif tabella[n] != c:
                errori.append(f"docs/spec/index.md § 3: sezione {n} riporta {tabella[n]} requisiti, il conteggio dà {c}")
        mt = re.search(r"^\| \*\*totale\*\* \|[^|\n]*\| \*\*(\d+)\*\* \|$", testo, re.M)
        if mt and int(mt.group(1)) != sum(conti.values()):
            errori.append(f"docs/spec/index.md § 3: totale {mt.group(1)}, il conteggio dà {sum(conti.values())}")
    return errori


def controlla(radice: Path) -> list[str]:
    return controlla_link(radice) + controlla_versioni(radice) + controlla_llms(radice) + controlla_indice(radice)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--radice", type=Path, default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--conta", action="store_true", help="stampa il conteggio dei requisiti per sezione")
    a = ap.parse_args(argv)
    if a.conta:
        conti = conta_requisiti(a.radice / "docs" / "spec")
        for n, c in conti.items():
            print(f"{n} {c}")
        print(f"totale {sum(conti.values())}")
        return 0
    errori = controlla(a.radice)
    for e in errori:
        print(e)
    print(f"controlla_docs: {len(errori)} problemi" if errori else "controlla_docs: tutto allineato")
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(main())
