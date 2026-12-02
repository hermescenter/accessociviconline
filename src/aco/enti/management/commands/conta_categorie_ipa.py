# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rigenera i numeri del collaudo delle categorie IPA (#13) da un file IndicePA, senza toccare il database.

    aco conta_categorie_ipa amministrazioni.txt [--sha256 <atteso>] [--regione Lazio] [--categoria L6]
"""
import hashlib
import json
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from aco.enti.indicepa import leggi_righe


def conta(contenuto: bytes, regione: str = "Lazio", categoria: str = "L6") -> dict:
    ignote = Counter()
    righe, duplicati = leggi_righe(contenuto, ignote)
    filtro = [r for r in righe if (r.get("categoria_ipa") or "").lower() == categoria.lower()
              and (r.get("regione") or "").lower() == regione.lower()]
    return {
        "sha256": hashlib.sha256(contenuto).hexdigest(),
        "enti": len(righe),
        "duplicati": duplicati,
        "con_categoria": sum(1 for r in righe if r.get("categoria_ipa")),
        "enti_locali_o_regioni": sum(1 for r in righe if r.get("ente_locale_o_regione")),
        "categorie_non_riconosciute": sum(ignote.values()),
        f"{categoria}_{regione}": len(filtro),
        f"{categoria}_{regione}_con_pec": sum(1 for r in filtro if r.get("pec_istituzionale")),
    }


class Command(BaseCommand):
    help = "Conta enti, categorie ed enti locali in un file IndicePA (collaudo riproducibile di #13)"

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--sha256", help="sha256 atteso del file: se diverso il comando si ferma")
        parser.add_argument("--regione", default="Lazio")
        parser.add_argument("--categoria", default="L6")

    def handle(self, file, sha256=None, regione="Lazio", categoria="L6", **_):
        contenuto = Path(file).read_bytes()
        esito = conta(contenuto, regione, categoria)
        if sha256 and esito["sha256"] != sha256.lower():
            raise CommandError(f"sha256 {esito['sha256']} diverso dall'atteso {sha256}")
        self.stdout.write(json.dumps(esito, ensure_ascii=False, indent=1))
