# SPDX-License-Identifier: AGPL-3.0-or-later
"""Categorie degli enti IndicePA (codice, nome, tipologia) lette dal file open data «categorie-enti»
(dataset 1c7034cd-…, risorsa 84ebb2e7-…, export CSV del datastore scaricato il 2/12/2026), tenuto così com'è
in `categorie-enti.csv` (sha256 in SHA256_CSV, verificato dai test). Servono a «amministrazioni.txt», che porta
la categoria solo in parole: tipologia_istat = Nome_categoria, tipologia_amm = Tipologia_categoria
(spec 06 ENT-R04d, issue #13). Per aggiornarla si sostituisce il file e si aggiorna lo sha256.
"""
import csv
from pathlib import Path

FILE_CSV = Path(__file__).with_name("categorie-enti.csv")
SHA256_CSV = "9889989d43c40b5ad4ae16d98121de4c86d9a93f65b500de4b39b87bd52ab6ee"
URL_CSV = ("https://indicepa.gov.it/ipa-dati/datastore/dump/84ebb2e7-0e61-427b-a1dd-ab8bb2a84f07?format=csv")

with FILE_CSV.open(encoding="utf-8-sig", newline="") as f:
    CATEGORIE = [(r["Codice_categoria"].strip(), r["Nome_categoria"].strip(), r["Tipologia_categoria"].strip())
                 for r in csv.DictReader(f)]
# Il nome da solo è ambiguo solo per «Gestori di Pubblici Servizi» (L37 / S01G): decide la tipologia
PER_NOME_E_TIPOLOGIA = {(n, t): c for c, n, t in CATEGORIE}
NOMI = {c: n for c, n, _ in CATEGORIE}


def codice(nome: str, tipologia: str = "") -> str | None:
    """Codice di categoria da tipologia_istat (+ tipologia_amm); None se non riconosciuta o ambigua."""
    nome, tipologia = (nome or "").strip(), (tipologia or "").strip()
    if (nome, tipologia) in PER_NOME_E_TIPOLOGIA:
        return PER_NOME_E_TIPOLOGIA[(nome, tipologia)]
    trovati = {c for (n, _), c in PER_NOME_E_TIPOLOGIA.items() if n == nome}
    return trovati.pop() if len(trovati) == 1 else None
