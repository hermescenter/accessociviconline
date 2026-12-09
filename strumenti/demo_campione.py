# SPDX-License-Identifier: AGPL-3.0-or-later
"""Costruisce il campione di dati REALI dell'istanza demo (src/aco/demo/dati/), da rieseguire quando cambiano le fonti.

Fonti (dell'osservatorio analisi-spesa-ict, sullo stesso server; sha256 scritti in FONTI.json):

- IndicePA «amministrazioni.txt» dal mirror content-addressed dell'osservatorio: righe degli enti del campione, senza
  nome, cognome e titolo del responsabile e senza gli indirizzi di posta secondari (alla demo non servono);
- ``esiti/<data>/accesso-civico/campagne/richieste.csv.gz``: le richieste programmate delle campagne A-E con enti e CIG
  reali; si tiene una riga per (ente, campagna), con al massimo 10 CIG;
- ``config/accesso-civico/campagne/cmp-ict-*.yaml``: definizione delle 5 campagne (titolo, scopo, modello);
- ``riepilogo.json`` della stessa data: la programmazione (limiti, caselle, taratura, ordine delle campagne);
- ``esempi/categorie`` e ``esempi/estrazione`` di questo repository (categorie di richiesta e schemi di estrazione).

Il campione è deterministico (seme fisso): enti ordinati per sha256(seme + codice IPA), con quote per campagna perché
ogni scala («piccola», «media», «grande») abbia enti di tutte e cinque. Uso:

    python strumenti/demo_campione.py [--osservatorio /home/mxmap.it/analisi-spesa-ict] [--data 2026-12-07]
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import shutil
from pathlib import Path

SEME = "aco-demo-1"
DEST = Path(__file__).resolve().parent.parent / "src" / "aco" / "demo" / "dati"
IPA = ("archivio/mirror/indicepa.gov.it/ipa-dati/dataset/502ff370-1b2c-4310-94c7-f39ceb7500e3/resource/"
       "3ed63523-ff9c-41f6-a6fe-980f3d9e501f/download/amministrazioni.txt")
SENZA = {"nome_resp", "cogn_resp", "titolo_resp", "url_facebook", "url_twitter", "url_youtube", "url_linkedin",
         *(f"{p}mail{i}" for p in ("", "tipo_") for i in range(2, 6))}  # solo il domicilio digitale principale
CAMPAGNE = ("cmp-ict-a-convenzioni-documenti", "cmp-ict-b-convenzioni-acquisti", "cmp-ict-c-psn-progetti",
            "cmp-ict-d-contratti-incerti", "cmp-ict-e-pnrr-residuo")
# enti per campagna nel campione completo (la scala «grande» li usa tutti; le altre ne prendono i primi)
QUOTE = {"cmp-ict-a-convenzioni-documenti": 12, "cmp-ict-b-convenzioni-acquisti": 220,
         "cmp-ict-c-psn-progetti": 200, "cmp-ict-d-contratti-incerti": 520, "cmp-ict-e-pnrr-residuo": 320}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _ordine(x: str) -> str:
    return hashlib.sha256(f"{SEME}:{x}".encode()).hexdigest()


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--osservatorio", default="/home/mxmap.it/analisi-spesa-ict")
    a.add_argument("--data", default="2026-12-07")
    args = a.parse_args()
    oss = Path(args.osservatorio)
    cartella = oss / "esiti" / args.data / "accesso-civico" / "campagne"
    ipa_file = oss / IPA
    testo = ipa_file.read_bytes().decode("utf-8-sig")
    lettore = csv.DictReader(io.StringIO(testo), delimiter="\t")
    ipa = {r["cod_amm"]: r for r in lettore}
    colonne = [c for c in lettore.fieldnames if c not in SENZA]

    righe = list(csv.DictReader(gzip.open(cartella / "richieste.csv.gz", "rt", encoding="utf-8")))
    per_campagna: dict[str, dict[str, dict]] = {c: {} for c in CAMPAGNE}
    for r in righe:
        cod = r["codice_ipa"]
        if r["campagna"] not in per_campagna or cod not in ipa or (ipa[cod].get("tipo_mail1") or "").lower() != "pec":
            continue
        per_campagna[r["campagna"]].setdefault(cod, r)  # la prima riga (giro 1) dell'ente nella campagna
    scelti: dict[str, list[dict]] = {}
    for camp in CAMPAGNE:
        cand = sorted(per_campagna[camp], key=_ordine)[:QUOTE[camp]]
        for cod in cand:
            scelti.setdefault(cod, []).append(per_campagna[camp][cod])
    # enti dello stesso ente in più campagne: restano tutte le sue righe delle campagne scelte
    for cod in list(scelti):
        for camp in CAMPAGNE:
            r = per_campagna[camp].get(cod)
            if r and r not in scelti[cod]:
                scelti[cod].append(r)
    DEST.mkdir(parents=True, exist_ok=True)
    with open(DEST / "enti.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=colonne, delimiter="\t", extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for cod in sorted(scelti, key=_ordine):
            w.writerow({k: ipa[cod].get(k, "") for k in colonne})
    with gzip.open(DEST / "richieste.csv.gz", "wt", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["ordine", "campagna", "sotto", "codice_ipa", "cig", "anni", "importo", "documenti"])
        for cod in sorted(scelti, key=_ordine):
            for r in sorted(scelti[cod], key=lambda x: CAMPAGNE.index(x["campagna"])):
                cig = [c for c in r["cig"].split() if c][:10]
                docs = json.loads(r["documenti"] or "[]")
                docs = [d if len(d) <= 400 else d[:397].rstrip() + "…" for d in docs][:5]
                w.writerow([_ordine(cod)[:12], r["campagna"], r["sotto"], cod, " ".join(cig), r["anni"],
                            r["importo"], json.dumps(docs, ensure_ascii=False)])
    (DEST / "campagne").mkdir(exist_ok=True)
    fonti = {"seme": SEME, "data": args.data, "file": {}}
    for camp in CAMPAGNE:
        src = oss / "config" / "accesso-civico" / "campagne" / f"{camp}.yaml"
        shutil.copyfile(src, DEST / "campagne" / src.name)
        fonti["file"][f"campagne/{src.name}"] = {"origine": str(src.relative_to(oss)), "sha256": _sha(src)}
    radice = Path(__file__).resolve().parent.parent
    for sotto in ("categorie", "estrazione"):  # esempi del repository (non sono nel pacchetto installato)
        (DEST / sotto).mkdir(exist_ok=True)
        for f in sorted((radice / "esempi" / sotto).glob("*.yaml")):
            shutil.copyfile(f, DEST / sotto / f.name)
            fonti["file"][f"{sotto}/{f.name}"] = {"origine": f"esempi/{sotto}/{f.name}", "sha256": _sha(f)}
    riep = json.loads((cartella / "riepilogo.json").read_text(encoding="utf-8"))
    (DEST / "programma.json").write_text(json.dumps({"versione": riep.get("versione"), "data": riep.get("data"),
                                                     "programma": riep.get("programma")}, ensure_ascii=False, indent=1)
                                         + "\n", encoding="utf-8")
    for nome, p in (("enti.tsv", ipa_file), ("richieste.csv.gz", cartella / "richieste.csv.gz"),
                    ("programma.json", cartella / "riepilogo.json")):
        fonti["file"][nome] = {"origine": str(p.relative_to(oss)), "sha256": _sha(p)}
    fonti["enti"] = len(scelti)
    fonti["righe"] = sum(len(v) for v in scelti.values())
    (DEST / "FONTI.json").write_text(json.dumps(fonti, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(scelti)} enti, {fonti['righe']} righe in {DEST}")


if __name__ == "__main__":
    main()
